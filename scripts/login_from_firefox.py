#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["loguru==0.7.3"]
# ///
"""Import an existing host Firefox AtCoder session into the running dev container."""

import argparse
import configparser
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from loguru import logger


class LoginError(Exception):
    """An actionable error whose message never includes cookie values."""


def expiry_seconds(expiry: int) -> int:
    """Accept Firefox timestamps stored in either seconds or milliseconds."""
    return expiry // 1000 if expiry >= 100_000_000_000 else expiry


def discover_profiles(home: Path) -> list[Path]:
    roots = [
        home / ".mozilla/firefox",
        home / "snap/firefox/common/.mozilla/firefox",
        home / ".config/mozilla/firefox",
    ]
    profiles = set()
    for root in roots:
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read(root / "profiles.ini")
            for section in config.sections():
                if not section.startswith("Profile") or not config.has_option(section, "Path"):
                    continue
                path = Path(config.get(section, "Path"))
                if config.getboolean(section, "IsRelative", fallback=True):
                    path = root / path
                profiles.add((path / "cookies.sqlite").resolve())
        except (configparser.Error, ValueError, OSError):
            raise LoginError(f"Cannot read Firefox profile configuration under {root}.") from None
        profiles.update(path.resolve() for path in root.glob("*/cookies.sqlite"))
    return sorted(path for path in profiles if path.is_file())


def _signature(database: Path) -> tuple:
    signature = []
    for path in (database, Path(str(database) + "-wal")):
        try:
            info = path.stat()
            signature.append(
                (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
            )
        except FileNotFoundError:
            signature.append(None)
    return tuple(signature)


def read_session(database: Path) -> dict | None:
    """Read only AtCoder's default-profile session from a private DB/WAL snapshot."""
    rows = None
    for attempt in range(4):
        try:
            with tempfile.TemporaryDirectory(prefix="atcoder-firefox-") as directory:
                snapshot = Path(directory) / "cookies.sqlite"
                before = _signature(database)
                shutil.copyfile(database, snapshot)
                if before[1] is not None:
                    shutil.copyfile(str(database) + "-wal", str(snapshot) + "-wal")
                if before != _signature(database):
                    continue
                with closing(
                    sqlite3.connect(snapshot.as_uri() + "?mode=ro", uri=True, timeout=1)
                ) as connection:
                    rows = connection.execute(
                        "SELECT host, value, expiry FROM moz_cookies "
                        "WHERE host IN ('atcoder.jp', '.atcoder.jp') "
                        "AND name = 'REVEL_SESSION' AND path = '/' AND originAttributes = ''"
                    ).fetchall()
                break
        except (OSError, sqlite3.Error):
            if attempt == 3:
                raise LoginError(
                    f"Cannot take a stable Firefox cookie snapshot: {database}. Close Firefox and retry."
                ) from None
        time.sleep(0.05)
    if rows is None:
        raise LoginError(f"Firefox cookies kept changing: {database}. Close Firefox and retry.")
    candidates = []
    for domain, value, expiry in rows:
        try:
            expires = expiry_seconds(int(expiry))
        except (TypeError, ValueError):
            continue
        if (
            expires > time.time()
            and isinstance(value, str)
            and value
            and not any(ord(c) < 32 or ord(c) == 127 for c in value)
        ):
            candidates.append({"domain": domain, "value": value, "expires": expires})
    if len({cookie["value"] for cookie in candidates}) > 1:
        raise LoginError(
            f"Multiple distinct AtCoder sessions exist in {database}. Sign out and sign in again in that profile."
        )
    return max(candidates, key=lambda item: item["expires"], default=None)


def select_session(profile: Path | None, home: Path) -> tuple[Path, dict]:
    if profile is not None:
        database = profile.expanduser().resolve()
        if database.is_dir():
            database /= "cookies.sqlite"
        if not database.is_file():
            raise LoginError(f"Firefox cookies.sqlite was not found: {database}.")
        candidates = [database]
    else:
        candidates = discover_profiles(home)
    usable = []
    errors = []
    for database in candidates:
        try:
            cookie = read_session(database)
        except LoginError as error:
            errors.append(str(error))
            continue
        if cookie is not None:
            usable.append((database, cookie))
    # An unreadable profile may contain another account, so never guess its identity.
    if errors:
        raise LoginError(errors[0] + " Use --profile to select a readable profile explicitly.")
    if not usable:
        raise LoginError(
            "No unexpired AtCoder session was found. Sign in at https://atcoder.jp/ in host Firefox, then retry."
        )
    if len(usable) > 1:
        paths = "\n".join(f"  {database}" for database, _ in usable)
        raise LoginError(
            "Multiple Firefox profiles have AtCoder sessions. Select one with --profile:\n" + paths
        )
    return usable[0]


# Cookie JSON travels only over stdin. The container never receives a browser profile.
CONTAINER_IMPORTER = r"""
import http.cookiejar
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from onlinejudge.utils import default_cookie_path


def run():
    data = json.load(sys.stdin)
    if (data.get("domain") not in ("atcoder.jp", ".atcoder.jp")
            or not isinstance(data.get("value"), str) or not data["value"]
            or any(ord(c) < 32 or ord(c) == 127 for c in data["value"])
            or not isinstance(data.get("expires"), int) or data["expires"] <= time.time()):
        return {"ok": False, "error": "The imported AtCoder session is invalid or expired."}
    destination = Path(default_cookie_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    jar = http.cookiejar.LWPCookieJar()
    if destination.exists():
        jar.load(str(destination), ignore_discard=True, ignore_expires=True)
    for cookie in list(jar):
        if cookie.name == "REVEL_SESSION" and cookie.domain in ("atcoder.jp", ".atcoder.jp"):
            jar.clear(cookie.domain, cookie.path, cookie.name)
    dotted = data["domain"].startswith(".")
    jar.set_cookie(http.cookiejar.Cookie(
        version=0, name="REVEL_SESSION", value=data["value"], port=None,
        port_specified=False, domain=data["domain"], domain_specified=dotted,
        domain_initial_dot=dotted, path="/", path_specified=True, secure=True,
        expires=data["expires"], discard=False, comment=None, comment_url=None,
        rest={"HttpOnly": None}, rfc2109=False,
    ))
    descriptor, temporary = tempfile.mkstemp(prefix=".cookie-import-", dir=destination.parent)
    os.close(descriptor)
    try:
        jar.save(temporary, ignore_discard=True, ignore_expires=True)
        result = subprocess.run(
            ["oj", "--cookie", temporary, "login", "--check", "https://atcoder.jp/"],
            capture_output=True, timeout=40,
        )
        if result.returncode:
            return {"ok": False, "error": "AtCoder login verification failed. Sign in again in host Firefox and retry; also check container network access."}
        os.chmod(temporary, 0o600)
        os.replace(temporary, destination)
        return {"ok": True, "cookie_path": str(destination)}
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


try:
    result = run()
except subprocess.TimeoutExpired:
    result = {"ok": False, "error": "AtCoder login verification timed out; existing cookies were preserved."}
except Exception as error:
    result = {"ok": False, "error": "Cookie import failed (" + type(error).__name__ + "); existing cookies were preserved."}
print(json.dumps(result))
sys.exit(0 if result["ok"] else 1)
"""


def import_session(cookie: dict, repository: Path) -> str:
    try:
        status = subprocess.run(
            ["docker", "compose", "ps", "--status", "running", "--services"],
            cwd=repository,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if status.returncode or "dev" not in status.stdout.splitlines():
            raise LoginError("The dev service is not running. Run docker compose up -d dev first.")
        result = subprocess.run(
            [
                "docker",
                "compose",
                "exec",
                "-T",
                "--user",
                "atcoder",
                "dev",
                "python",
                "-c",
                CONTAINER_IMPORTER,
            ],
            cwd=repository,
            input=json.dumps(cookie),
            capture_output=True,
            text=True,
            timeout=55,
        )
    except subprocess.TimeoutExpired:
        raise LoginError(
            "Docker or AtCoder login verification timed out. Check container status and retry."
        ) from None
    except OSError:
        raise LoginError(
            "Cannot run Docker Compose. Check that Docker is installed and accessible."
        ) from None
    try:
        report = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise LoginError(
            "The container could not run the cookie importer. Check its Python and online-judge-tools installation."
        ) from None
    if result.returncode or not report.get("ok"):
        raise LoginError(
            report.get(
                "error", "AtCoder login verification failed; existing cookies were preserved."
            )
        )
    return report["cookie_path"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile", type=Path, help="Host Firefox profile directory or cookies.sqlite path"
    )
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[1]
    log_path = repository / ".ac/logs/oj-login.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger.remove()
    logger.add(
        sys.stdout,
        format="{time:HH:mm:ss} | {level:<7} | {message}",
        backtrace=False,
        diagnose=False,
    )
    logger.add(log_path, rotation="1 MB", retention=3, backtrace=False, diagnose=False)
    try:
        profile, cookie = select_session(args.profile, Path.home())
        logger.info("Reading AtCoder session from {}", profile)
        destination = import_session(cookie, repository)
        logger.success("AtCoder login verified; container cookie jar updated: {}", destination)
        return 0
    except LoginError as error:
        logger.error("{}", error)
        return 1
    except Exception as error:
        logger.error(
            "Login helper failed ({}). No cookie values are included in logs.", type(error).__name__
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
