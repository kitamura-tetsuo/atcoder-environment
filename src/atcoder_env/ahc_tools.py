"""Download, build, and cache official AHC generators and local judges."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from bs4 import BeautifulSoup
from loguru import logger

from atcoder_env.config import Config
from atcoder_env.external import task_parts
from atcoder_env.official_corpus import (
    MAX_ARCHIVE_BYTES,
    MAX_TOTAL_BYTES,
    download_archive,
    is_heuristic,
    official_archive,
)
from atcoder_env.runner import run_program

MAX_ARCHIVE_FILES = 20_000
BUILD_TIMEOUT = 900.0
BUILD_OUTPUT_LIMIT = 16 * 1024 * 1024


@dataclass(frozen=True)
class OfficialTools:
    root: Path
    url: str
    source_task_url: str
    source_url: str
    archive_sha256: str
    project_dir: Path
    interactive: bool

    @property
    def directory(self) -> Path:
        return self.root / ".ac" / "ahc" / self.archive_sha256

    @property
    def archive_path(self) -> Path:
        return self.directory / "tools.zip"

    @property
    def statement_path(self) -> Path:
        return self.directory / "statement.html"

    @property
    def gen(self) -> Path:
        return self.project_dir / "target" / "release" / "gen"

    @property
    def vis(self) -> Path:
        return self.project_dir / "target" / "release" / "vis"

    @property
    def tester(self) -> Path | None:
        return self.project_dir / "target" / "release" / "tester" if self.interactive else None


def _problem_url(config: Config) -> str:
    if not config.url or not is_heuristic(config.url):
        raise ValueError("Official local tools require an AHC problem URL in atcoder.toml")
    contest, task = task_parts(config.url)
    return f"https://atcoder.jp/contests/{contest}/tasks/{task}"


def _cache_root(config: Config) -> Path:
    root = config.root.resolve()
    target = root / ".ac" / "ahc"
    if not target.resolve().is_relative_to(root):
        raise ValueError("The AHC tool cache must stay inside its problem workspace")
    return target


def _relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ValueError("Unsafe path in official tools archive")
    parts = value.rstrip("/").split("/")
    if any(part in {"", ".", ".."} or ":" in part for part in parts):
        raise ValueError("Unsafe path in official tools archive")
    path = PurePosixPath(*parts)
    if path.is_absolute():
        raise ValueError("Unsafe path in official tools archive")
    return path


def _extract_project(data: bytes, destination: Path) -> tuple[Path, bool]:
    """Validate the entire archive before creating any extracted files."""
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("Official tools ZIP exceeds local download cap")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > MAX_ARCHIVE_FILES:
                raise ValueError("Official tools ZIP contains too many files or is empty")
            if sum(entry.file_size for entry in entries) > MAX_TOTAL_BYTES:
                raise ValueError("Official tools ZIP exceeds local expanded size cap")
            normalized: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
            names: set[PurePosixPath] = set()
            files: set[PurePosixPath] = set()
            for entry in entries:
                path = _relative_path(entry.filename)
                mode = entry.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if kind not in {0, stat.S_IFREG, stat.S_IFDIR}:
                    raise ValueError(
                        "Links and special files are not allowed in official tools ZIP"
                    )
                if path in names:
                    raise ValueError("Duplicate path in official tools ZIP")
                if entry.flag_bits & 1:
                    raise ValueError("Encrypted official tools ZIP is unsupported")
                names.add(path)
                if not entry.is_dir():
                    files.add(path)
                normalized.append((entry, path))
            if any(parent in files for path in names for parent in path.parents):
                raise ValueError("Conflicting file and directory paths in official tools ZIP")
            manifests = [path for path in files if path.name == "Cargo.toml"]
            if len(manifests) != 1:
                raise ValueError("Official tools ZIP must contain one Cargo.toml project")
            project = manifests[0].parent
            required = {project / "src/bin/gen.rs", project / "src/bin/vis.rs"}
            if not required <= files:
                raise ValueError("Official tools ZIP must contain the gen and vis Rust binaries")
            interactive = project / "src/bin/tester.rs" in files
            destination.mkdir(parents=True, exist_ok=False)
            for entry, path in normalized:
                target = destination.joinpath(*path.parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output)
            return destination.joinpath(*project.parts), interactive
    except (zipfile.BadZipFile, RuntimeError) as error:
        raise ValueError(f"Cannot extract official tools ZIP: {error}") from error


def _write_manifest(tools: OfficialTools, statement_sha256: str) -> None:
    target = tools.root / ".ac" / "ahc" / "manifest.json"
    data = {
        "version": 1,
        "url": tools.url,
        "source_task_url": tools.source_task_url,
        "source_url": tools.source_url,
        "archive_sha256": tools.archive_sha256,
        "statement_sha256": statement_sha256,
        "project": tools.project_dir.relative_to(tools.directory / "sources").as_posix(),
        "interactive": tools.interactive,
    }
    temporary = target.with_name(f"manifest-{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def _read_manifest(config: Config) -> OfficialTools:
    url = _problem_url(config)
    path = _cache_root(config) / "manifest.json"
    if not path.is_file() or path.stat().st_size > 65_536:
        raise ValueError("Official AHC local tools have not been prepared")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid official AHC tools manifest") from error
    required = {
        "version",
        "url",
        "source_task_url",
        "source_url",
        "archive_sha256",
        "statement_sha256",
        "project",
        "interactive",
    }
    if not isinstance(data, dict) or data.keys() != required or type(data["version"]) is not int:
        raise ValueError("Invalid official AHC tools manifest")
    if data["version"] != 1 or data["url"] != url or type(data["interactive"]) is not bool:
        raise ValueError("Official AHC tools manifest does not match this problem")
    for field in ("archive_sha256", "statement_sha256"):
        if not isinstance(data[field], str) or not re.fullmatch(r"[a-f0-9]{64}", data[field]):
            raise ValueError("Invalid official AHC tool checksum")
    contest, _ = task_parts(url)
    if (
        not isinstance(data["source_url"], str)
        or not re.fullmatch(
            r"https://img\.atcoder\.jp/" + re.escape(contest) + r"/[A-Za-z0-9_-]+\.zip",
            data["source_url"],
        )
        or not isinstance(data["source_task_url"], str)
        or task_parts(data["source_task_url"])[0] != contest
    ):
        raise ValueError("Invalid official AHC tools source")
    relative = PurePosixPath() if data["project"] == "." else _relative_path(data["project"])
    directory = _cache_root(config) / data["archive_sha256"]
    project = directory / "sources" / relative
    if not directory.resolve().is_relative_to(
        _cache_root(config).resolve()
    ) or not project.resolve().is_relative_to(directory.resolve()):
        raise ValueError("Official AHC project escapes its tool cache")
    result = OfficialTools(
        root=config.root.resolve(),
        url=url,
        source_task_url=data["source_task_url"],
        source_url=data["source_url"],
        archive_sha256=data["archive_sha256"],
        project_dir=project,
        interactive=data["interactive"],
    )
    for file, checksum, limit in (
        (result.archive_path, data["archive_sha256"], MAX_ARCHIVE_BYTES),
        (result.statement_path, data["statement_sha256"], 4 * 1024 * 1024),
    ):
        if (
            not file.is_file()
            or file.stat().st_size > limit
            or hashlib.sha256(file.read_bytes()).hexdigest() != checksum
        ):
            raise ValueError(f"Missing or changed official AHC source: {file}")
    return result


def _executables_exist(tools: OfficialTools) -> bool:
    required = [tools.gen, tools.vis]
    if tools.tester is not None:
        required.append(tools.tester)
    return all(
        path.is_file()
        and path.resolve().is_relative_to(tools.project_dir.resolve())
        and os.access(path, os.X_OK)
        for path in required
    )


def _binaries_ready(tools: OfficialTools) -> bool:
    marker = tools.directory / "build-success.txt"
    return (
        marker.is_file()
        and marker.stat().st_size == 65
        and marker.read_text(encoding="ascii") == tools.archive_sha256 + "\n"
        and _executables_exist(tools)
    )


def load_tools(config: Config) -> OfficialTools:
    """Load prepared tools without downloads, compiler invocation, or source changes."""
    try:
        tools = _read_manifest(config)
        if not _binaries_ready(tools):
            raise ValueError("Official AHC binaries are missing or not executable")
        return tools
    except (OSError, ValueError) as error:
        url = config.url or "<AHC task URL>"
        raise ValueError(
            f"{error}. Run `ac prepare {url} --directory {config.root}` "
            "to download/build the official local tools."
        ) from error


def _build(tools: OfficialTools) -> None:
    cargo = shutil.which("cargo")
    if cargo is None:
        raise ValueError(
            "Cargo was not found. Rebuild the development image with `docker compose build` "
            "and reopen the development container, or install a Rust toolchain with rustup. "
            "Then rerun ac prepare; the downloaded tools are cached."
        )
    command = [
        cargo,
        "build",
        "--release",
        "--bins",
        "--manifest-path",
        str(tools.project_dir / "Cargo.toml"),
        "--target-dir",
        str(tools.project_dir / "target"),
    ]
    if (tools.project_dir / "Cargo.lock").is_file():
        command.append("--locked")
    log = tools.directory / "build.log"
    marker = tools.directory / "build-success.txt"
    marker.unlink(missing_ok=True)
    logger.info("Building official AHC tools with Cargo (release): {}", tools.project_dir)
    logger.info("Cargo build log: {}", log)
    result = run_program(
        command,
        "",
        cwd=tools.project_dir,
        timeout=BUILD_TIMEOUT,
        output_limit=BUILD_OUTPUT_LIMIT,
    )
    log.write_text(result.stdout + result.stderr, encoding="utf-8")
    if result.stdout.strip():
        logger.info("{}", result.stdout.rstrip())
    if result.stderr.strip():
        logger.info("{}", result.stderr.rstrip())
    if result.status != "ok" or not _executables_exist(tools):
        raise ValueError(
            f"Official AHC Cargo build failed ({result.status}); see {log}. "
            "Use a current Rust toolchain (edition 2024 requires Rust 1.85 or newer) "
            "and rerun ac prepare. The downloaded source is cached."
        )
    marker.write_text(tools.archive_sha256 + "\n", encoding="ascii")
    logger.info("Official AHC tools are ready: {}", tools.gen.parent)


def prepare_tools(config: Config) -> OfficialTools:
    """Fetch official source once and build missing release binaries on every retry."""
    from atcoder_env.constraints import fetch_statement

    url = _problem_url(config)
    cache = _cache_root(config)
    if (cache / "manifest.json").exists():
        tools = _read_manifest(config)
        if _binaries_ready(tools):
            logger.info("Reusing built official AHC tools: {}", tools.gen.parent)
            return tools
        if not (tools.project_dir / "Cargo.toml").is_file():
            sources = tools.directory / "sources"
            if sources.exists():
                shutil.rmtree(sources)
            project, interactive = _extract_project(tools.archive_path.read_bytes(), sources)
            if project != tools.project_dir or interactive != tools.interactive:
                raise ValueError("Official AHC archive no longer matches its manifest")
        _build(tools)
        return tools

    html = fetch_statement(url)
    source_task_url = url
    contest, task = task_parts(url)
    page = BeautifulSoup(html, "html.parser")
    if page.select_one(".lang-en") is None and task == contest + "_b":
        title = page.title.get_text(" ", strip=True) if page.title else ""
        if "A-Final" not in title or "System Test" not in title:
            raise ValueError("No English AHC statement; cannot identify a final-test alias")
        source_task_url = f"https://atcoder.jp/contests/{contest}/tasks/{contest}_a"
        html = fetch_statement(source_task_url)
    source_url, declared_interactive = official_archive(html, source_task_url)
    logger.info("Downloading official AHC local tools: {}", source_url)
    data = download_archive(source_url)
    digest = hashlib.sha256(data).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    directory = cache / digest
    staging = cache / f"prepare-{uuid4().hex}"
    staging.mkdir()
    try:
        project, has_tester = _extract_project(data, staging / "sources")
        if declared_interactive and not has_tester:
            raise ValueError("Interactive AHC archive has no official tester.rs")
        relative = project.relative_to(staging)
        (staging / "tools.zip").write_bytes(data)
        (staging / "statement.html").write_bytes(html)
        if directory.exists():
            raise ValueError(
                f"An incomplete AHC cache already exists at {directory}; inspect it before retrying"
            )
        staging.rename(directory)
        tools = OfficialTools(
            root=config.root.resolve(),
            url=url,
            source_task_url=source_task_url,
            source_url=source_url,
            archive_sha256=digest,
            project_dir=directory / relative,
            interactive=has_tester,
        )
        _write_manifest(tools, hashlib.sha256(html).hexdigest())
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    _build(tools)
    return tools
