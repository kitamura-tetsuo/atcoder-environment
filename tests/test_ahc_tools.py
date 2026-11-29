"""Exercise official source validation, build caching, and repair without network access."""

from __future__ import annotations

import io
import json
import stat
import zipfile

import pytest

from atcoder_env import ahc_tools, constraints
from atcoder_env.config import Config
from atcoder_env.runner import RunResult

URL = "https://atcoder.jp/contests/ahc073/tasks/ahc073_a"
SOURCE = "https://img.atcoder.jp/ahc073/example.zip"


def statement(*, interactive: bool = False) -> bytes:
    return (
        '<span class="lang-en">'
        + ("This is an interactive task." if interactive else "Input")
        + f'<a href="{SOURCE}">Local version</a></span>'
    ).encode()


def archive(
    *,
    interactive: bool = False,
    extra: tuple[str, bytes] | None = None,
    lock: bool = False,
    symlink: bool = False,
) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as source:
        source.writestr("tools/Cargo.toml", '[package]\nname = "tools"\nedition = "2024"\n')
        source.writestr("tools/src/bin/gen.rs", "fn main() {}\n")
        source.writestr("tools/src/bin/vis.rs", "fn main() {}\n")
        if interactive:
            source.writestr("tools/src/bin/tester.rs", "fn main() {}\n")
        if lock:
            source.writestr("tools/Cargo.lock", "version = 4\n")
        if extra:
            source.writestr(*extra)
        if symlink:
            entry = zipfile.ZipInfo("tools/link")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            source.writestr(entry, "../../outside")
    return buffer.getvalue()


@pytest.fixture
def environment(monkeypatch, tmp_path):
    config = Config(root=tmp_path, url=URL)
    calls = {"fetch": [], "download": [], "build": []}
    payload = {"html": statement(), "zip": archive()}

    def fetch(url):
        calls["fetch"].append(url)
        return payload["html"]

    def download(url):
        calls["download"].append(url)
        return payload["zip"]

    def build(command, input_data, *, cwd, timeout, output_limit):
        calls["build"].append(command)
        assert input_data == "" and timeout > 60 and output_limit > 1_048_576
        for source in (cwd / "src/bin").glob("*.rs"):
            binary = cwd / "target/release" / source.stem
            binary.parent.mkdir(parents=True, exist_ok=True)
            binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            binary.chmod(0o755)
        return RunResult(command, 0, "", "Finished release build\n", 0.01, "ok")

    monkeypatch.setattr(constraints, "fetch_statement", fetch)
    monkeypatch.setattr(ahc_tools, "download_archive", download)
    monkeypatch.setattr(ahc_tools.shutil, "which", lambda tool: "/usr/bin/cargo")
    monkeypatch.setattr(ahc_tools, "run_program", build)
    return config, payload, calls


def test_prepare_builds_and_reuses_official_tools(environment):
    config, payload, calls = environment
    payload["zip"] = archive(lock=True)
    tools = ahc_tools.prepare_tools(config)
    assert tools.gen.is_file() and tools.vis.is_file() and tools.tester is None
    assert tools.archive_path.read_bytes() == payload["zip"]
    assert tools.statement_path.read_bytes() == payload["html"]
    assert calls["fetch"] == [URL] and calls["download"] == [SOURCE]
    assert len(calls["build"]) == 1
    assert "--release" in calls["build"][0] and "--bins" in calls["build"][0]
    assert "--locked" in calls["build"][0]
    assert "Finished release build" in (tools.directory / "build.log").read_text()
    assert ahc_tools.prepare_tools(config) == tools
    assert ahc_tools.load_tools(config) == tools
    assert len(calls["fetch"]) == len(calls["download"]) == len(calls["build"]) == 1


def test_missing_binary_is_rebuilt_without_network(environment):
    config, _, calls = environment
    tools = ahc_tools.prepare_tools(config)
    tools.gen.unlink()
    with pytest.raises(ValueError, match="ac prepare"):
        ahc_tools.load_tools(config)
    assert ahc_tools.prepare_tools(config).gen.is_file()
    assert len(calls["fetch"]) == len(calls["download"]) == 1
    assert len(calls["build"]) == 2


def test_missing_sources_can_be_recovered_from_cached_archive(environment):
    config, _, calls = environment
    tools = ahc_tools.prepare_tools(config)
    ahc_tools.shutil.rmtree(tools.project_dir)
    restored = ahc_tools.prepare_tools(config)
    assert restored.gen.is_file() and (restored.project_dir / "Cargo.toml").is_file()
    assert len(calls["download"]) == 1


def test_interactive_tester_is_detected_and_built(environment):
    config, payload, _ = environment
    payload["zip"] = archive(interactive=True)
    tools = ahc_tools.prepare_tools(config)
    assert tools.interactive and tools.tester.is_file()
    assert ahc_tools.load_tools(config).tester == tools.tester


def test_declared_interactive_requires_tester(environment):
    config, payload, calls = environment
    payload["html"] = statement(interactive=True)
    with pytest.raises(ValueError, match="no official tester"):
        ahc_tools.prepare_tools(config)
    assert not calls["build"]
    assert not (config.root / ".ac/ahc/manifest.json").exists()


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", "tools/../../escape", "tools\\escape", "C:/escape"]
)
def test_archive_traversal_is_rejected_before_extraction(environment, name):
    config, payload, calls = environment
    payload["zip"] = archive(extra=(name, b"payload"))
    with pytest.raises(ValueError, match="Unsafe path"):
        ahc_tools.prepare_tools(config)
    assert not calls["build"]
    assert not list(config.root.rglob("gen.rs"))


def test_archive_symlinks_are_rejected(environment):
    config, payload, _ = environment
    payload["zip"] = archive(symlink=True)
    with pytest.raises(ValueError, match="Links and special files"):
        ahc_tools.prepare_tools(config)


def test_archive_duplicate_paths_are_rejected(environment):
    config, payload, _ = environment
    with pytest.warns(UserWarning, match="Duplicate name"):
        payload["zip"] = archive(extra=("tools/src/bin/gen.rs", b"duplicate"))
    with pytest.raises(ValueError, match="Duplicate path"):
        ahc_tools.prepare_tools(config)


def test_archive_expansion_limit_is_enforced(environment, monkeypatch):
    config, _, calls = environment
    monkeypatch.setattr(ahc_tools, "MAX_TOTAL_BYTES", 1)
    with pytest.raises(ValueError, match="expanded size"):
        ahc_tools.prepare_tools(config)
    assert not calls["build"]


def test_missing_cargo_retains_download_for_retry(environment, monkeypatch):
    config, _, calls = environment
    monkeypatch.setattr(ahc_tools.shutil, "which", lambda tool: None)
    with pytest.raises(ValueError, match="Cargo was not found"):
        ahc_tools.prepare_tools(config)
    assert (config.root / ".ac/ahc/manifest.json").exists()
    monkeypatch.setattr(ahc_tools.shutil, "which", lambda tool: "/usr/bin/cargo")
    assert ahc_tools.prepare_tools(config).gen.is_file()
    assert len(calls["fetch"]) == len(calls["download"]) == 1


def test_failed_build_saves_diagnostics_and_does_not_appear_ready(environment, monkeypatch):
    config, _, _ = environment

    def fail(command, *_args, **_kwargs):
        return RunResult(command, 101, "", "compiler diagnostic\n", 0.01, "runtime_error")

    monkeypatch.setattr(ahc_tools, "run_program", fail)
    with pytest.raises(ValueError, match="Cargo build failed"):
        ahc_tools.prepare_tools(config)
    logs = list(config.root.glob(".ac/ahc/*/build.log"))
    assert len(logs) == 1 and "compiler diagnostic" in logs[0].read_text()
    with pytest.raises(ValueError, match="ac prepare"):
        ahc_tools.load_tools(config)


def test_changed_archive_is_not_trusted(environment):
    config, _, calls = environment
    tools = ahc_tools.prepare_tools(config)
    tools.archive_path.write_bytes(b"modified")
    with pytest.raises(ValueError, match="changed official AHC source"):
        ahc_tools.load_tools(config)
    assert len(calls["build"]) == 1


def test_manifest_cannot_select_another_problem_or_escape_cache(environment):
    config, _, _ = environment
    ahc_tools.prepare_tools(config)
    manifest = config.root / ".ac/ahc/manifest.json"
    data = json.loads(manifest.read_text())
    data["project"] = "../../outside"
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Unsafe path"):
        ahc_tools.load_tools(config)
    data["project"] = "tools"
    data["url"] = URL.replace("073", "069")
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="does not match"):
        ahc_tools.load_tools(config)


def test_final_system_test_uses_original_statement(environment, monkeypatch):
    config, _, calls = environment
    config.url = URL.replace("_a", "_b")
    fetched = []

    def fetch(url):
        fetched.append(url)
        return b"<title>A-Final - System Test</title>" if url == config.url else statement()

    monkeypatch.setattr(constraints, "fetch_statement", fetch)
    tools = ahc_tools.prepare_tools(config)
    assert fetched == [config.url, URL]
    assert tools.url == config.url and tools.source_task_url == URL
    assert calls["download"] == [SOURCE]


def test_absent_tools_load_is_read_only(tmp_path):
    config = Config(root=tmp_path, url=URL)
    with pytest.raises(ValueError, match="ac prepare"):
        ahc_tools.load_tools(config)
    assert not list(tmp_path.iterdir())


def test_failed_build_cannot_reuse_partially_built_executables(environment, monkeypatch):
    config, _, _ = environment
    successful = ahc_tools.run_program

    def fail_after_outputs(command, *args, **kwargs):
        result = successful(command, *args, **kwargs)
        return RunResult(
            command, 101, result.stdout, "later binary failed\n", 0.01, "runtime_error"
        )

    monkeypatch.setattr(ahc_tools, "run_program", fail_after_outputs)
    with pytest.raises(ValueError, match="Cargo build failed"):
        ahc_tools.prepare_tools(config)
    assert list(config.root.glob(".ac/ahc/*/sources/tools/target/release/gen"))
    with pytest.raises(ValueError, match="ac prepare"):
        ahc_tools.load_tools(config)


def test_cached_digest_directory_cannot_escape_workspace(environment, tmp_path):
    config, _, _ = environment
    tools = ahc_tools.prepare_tools(config)
    external = tmp_path.parent / (tmp_path.name + "-outside")
    tools.directory.rename(external)
    tools.directory.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes its tool cache"):
        ahc_tools.load_tools(config)
