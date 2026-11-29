"""Exercise cookie scope, live Firefox snapshots, and atomic container imports."""

import http.cookiejar
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts/login_from_firefox.py"
SPEC = importlib.util.spec_from_file_location("login_from_firefox", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
login = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(login)


@pytest.mark.parametrize("expiry", [1_900_000_000, 1_900_000_000_123])
def test_normalizes_seconds_and_milliseconds(expiry):
    assert login.expiry_seconds(expiry) == 1_900_000_000


def create_database(path, rows, *, wal=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    if wal:
        connection.execute("PRAGMA locking_mode=EXCLUSIVE")
        connection.execute("PRAGMA journal_mode=WAL")
    connection.execute(
        "CREATE TABLE moz_cookies(host, name, value, path, expiry, originAttributes)"
    )
    connection.executemany("INSERT INTO moz_cookies VALUES (?, ?, ?, ?, ?, ?)", rows)
    connection.commit()
    return connection


def cookie_row(value="test-session", **overrides):
    row = dict(
        host="atcoder.jp",
        name="REVEL_SESSION",
        value=value,
        path="/",
        expiry=(int(time.time()) + 3600) * 1000,
        originAttributes="",
    )
    row.update(overrides)
    return tuple(row.values())


def test_filters_scope_and_reads_exclusively_locked_wal_snapshot(tmp_path):
    database = tmp_path / "cookies.sqlite"
    rows = [
        cookie_row(),
        cookie_row("wrong-host", host="other.atcoder.jp"),
        cookie_row("wrong-site", host="atcoder.jp.example.org"),
        cookie_row("wrong-name", name="OTHER_SESSION"),
        cookie_row("wrong-path", path="/other"),
        cookie_row("container-session", originAttributes="^userContextId=1"),
        cookie_row("expired-session", expiry=1),
    ]
    connection = create_database(database, rows, wal=True)
    try:
        assert Path(str(database) + "-wal").exists()
        with sqlite3.connect(database, timeout=0) as blocked:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                blocked.execute("SELECT * FROM moz_cookies").fetchall()
        cookie = login.read_session(database)
        assert cookie["value"] == "test-session"
        assert cookie["domain"] == "atcoder.jp"
        assert int(time.time()) < cookie["expires"] < int(time.time()) + 3601
    finally:
        connection.close()


def test_multiple_usable_profiles_require_explicit_selection(tmp_path):
    first = tmp_path / ".mozilla/firefox/first.default/cookies.sqlite"
    second = tmp_path / "snap/firefox/common/.mozilla/firefox/second.default/cookies.sqlite"
    create_database(first, [cookie_row("first-account")]).close()
    create_database(second, [cookie_row("second-account")]).close()
    with pytest.raises(login.LoginError, match="Multiple Firefox profiles") as error:
        login.select_session(None, tmp_path)
    assert "first-account" not in str(error.value)
    assert "second-account" not in str(error.value)
    path, cookie = login.select_session(first.parent, tmp_path)
    assert path == first
    assert cookie["value"] == "first-account"


def test_profiles_ini_resolves_external_profile(tmp_path):
    root = tmp_path / ".mozilla/firefox"
    root.mkdir(parents=True)
    external = tmp_path / "external-profile/cookies.sqlite"
    create_database(external, [cookie_row()]).close()
    (root / "profiles.ini").write_text(
        f"[Profile0]\nName=external\nIsRelative=0\nPath={external.parent}\n", encoding="utf-8"
    )
    assert login.discover_profiles(tmp_path) == [external]


def make_cookie(name, value, domain):
    return http.cookiejar.Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=False,
        domain_initial_dot=False,
        path="/",
        path_specified=True,
        secure=True,
        expires=int(time.time()) + 3600,
        discard=False,
        comment=None,
        comment_url=None,
        rest={},
        rfc2109=False,
    )


def run_importer(tmp_path, *, status):
    package = tmp_path / "onlinejudge"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "utils.py").write_text(
        "import os\nfrom pathlib import Path\ndefault_cookie_path = Path(os.environ['OJ_TEST_JAR'])\n",
        encoding="utf-8",
    )
    binary = tmp_path / "bin/oj"
    binary.parent.mkdir()
    binary.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "assert sys.argv[1] == '--cookie'\n"
        "assert sys.argv[3:] == ['login', '--check', 'https://atcoder.jp/']\n"
        "print('do-not-forward-validation-output')\n"
        "sys.exit(int(os.environ['OJ_TEST_STATUS']))\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    destination = tmp_path / "persisted/cookie.jar"
    destination.parent.mkdir()
    jar = http.cookiejar.LWPCookieJar(str(destination))
    jar.set_cookie(make_cookie("REVEL_SESSION", "old-session", "atcoder.jp"))
    jar.set_cookie(make_cookie("other-service", "other-token", "codeforces.com"))
    jar.save(ignore_discard=True)
    before = destination.read_bytes()
    environment = dict(
        os.environ,
        PYTHONPATH=str(tmp_path),
        PATH=str(binary.parent) + os.pathsep + os.environ["PATH"],
        OJ_TEST_JAR=str(destination),
        OJ_TEST_STATUS=str(status),
    )
    payload = {"domain": "atcoder.jp", "value": "new-session", "expires": int(time.time()) + 3600}
    result = subprocess.run(
        [sys.executable, "-c", login.CONTAINER_IMPORTER],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=environment,
        timeout=10,
    )
    assert "new-session" not in result.stdout + result.stderr
    assert "old-session" not in result.stdout + result.stderr
    assert "other-token" not in result.stdout + result.stderr
    assert "do-not-forward-validation-output" not in result.stdout + result.stderr
    assert list(destination.parent.glob(".cookie-import-*")) == []
    return result, destination, before


def test_failed_validation_preserves_existing_cookie_jar(tmp_path):
    result, destination, before = run_importer(tmp_path, status=1)
    assert result.returncode == 1
    assert json.loads(result.stdout)["ok"] is False
    assert destination.read_bytes() == before


def test_success_merges_session_and_persists_private_permissions(tmp_path):
    result, destination, _ = run_importer(tmp_path, status=0)
    assert result.returncode == 0
    assert json.loads(result.stdout)["ok"] is True
    jar = http.cookiejar.LWPCookieJar(str(destination))
    jar.load(ignore_discard=True)
    cookies = {(cookie.domain, cookie.name): cookie for cookie in jar}
    assert cookies[("atcoder.jp", "REVEL_SESSION")].value == "new-session"
    assert cookies[("atcoder.jp", "REVEL_SESSION")].secure
    assert cookies[("codeforces.com", "other-service")].value == "other-token"
    assert destination.stat().st_mode & 0o777 == 0o600
