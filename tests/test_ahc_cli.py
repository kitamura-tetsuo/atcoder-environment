"""Verify official AHC dispatch and safe prepare retries at the command boundary."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from atcoder_env import ahc_harness, ahc_tools
from atcoder_env.cli import main
from atcoder_env.workspace import create_workspace

URL = "https://atcoder.jp/contests/ahc073/tasks/ahc073_a"


def test_prepare_without_constraints_still_builds_tools(tmp_path, monkeypatch):
    seen = []
    statement = tmp_path / "statement.html"
    statement.write_text(
        '<span class="lang-en"><section><h3>Constraints</h3>'
        "<ul><li>All input values are integers.</li></ul></section>"
        "<section><h3>Input</h3><pre><var>N</var>\n</pre></section></span>"
    )

    def prepare(config):
        seen.append(config)
        return SimpleNamespace(statement_path=statement)

    monkeypatch.setattr(ahc_tools, "prepare_tools", prepare)
    root = tmp_path / "problem"
    assert main(["prepare", URL, "-d", str(root), "--no-constraints"]) == 0
    assert len(seen) == 1 and seen[0].url == URL
    assert seen[0].root == root
    assert "    n = ii()" in (root / "main.py").read_text()


def test_prepare_retry_preserves_all_user_source_and_configuration(tmp_path, monkeypatch):
    root = create_workspace(tmp_path / "problem", url=URL)
    for name, source in {
        "main.py": "print('user solution')\n",
        "brute.py": "raise AssertionError('must stay untouched')\n",
        "cases.py": "# Custom generator\nCASES_CONFIGURED = True\n",
        "constraints.toml": "# User constraints\n",
    }.items():
        (root / name).write_text(source)
    originals = {path.name: path.read_bytes() for path in root.iterdir() if path.is_file()}
    attempts = []
    statement = tmp_path / "statement.html"
    statement.write_text('<span class="lang-en"></span>')

    def prepare(config):
        attempts.append(config)
        if len(attempts) == 1:
            raise ValueError("Simulated Cargo build failure")
        return SimpleNamespace(statement_path=statement)

    monkeypatch.setattr(ahc_tools, "prepare_tools", prepare)
    assert main(["prepare", URL, "-d", str(root)]) == 2
    assert main(["prepare", URL, "-d", str(root)]) == 0
    assert {name: (root / name).read_bytes() for name in originals} == originals


def test_prepare_refuses_other_task_before_build(tmp_path, monkeypatch):
    root = create_workspace(tmp_path / "problem", url=URL)
    monkeypatch.setattr(ahc_tools, "prepare_tools", lambda config: pytest.fail("wrong task"))
    assert main(["prepare", URL.replace("073", "069"), "-d", str(root)]) == 2


def test_ahc_stress_does_not_load_example_generator_or_oracle(tmp_path, monkeypatch):
    root = create_workspace(tmp_path / "problem", url=URL)
    seen = []
    monkeypatch.setattr(
        ahc_harness, "stress_ahc", lambda config, **kwargs: seen.append(kwargs) or 1
    )
    assert main(["stress", str(root), "--max-examples", "7", "--seed", "42", "--budget", "12"]) == 1
    assert seen == [{"max_examples": 7, "seed": 42, "budget": 12.0}]


def test_ahc_bench_routes_generation_and_legacy_corpus_options(tmp_path, monkeypatch):
    root = create_workspace(tmp_path / "problem", url=URL)
    seen = []
    monkeypatch.setattr(
        ahc_harness, "benchmark_ahc", lambda config, **kwargs: seen.append(kwargs) or 0
    )
    assert main(["bench", str(root), "--cases", "4", "--seed", "123", "--repeat", "2"]) == 0
    assert seen[-1] == {"cases": 4, "seed": 123, "repeat": 2, "sizes": None}
    assert main(["bench", str(root), "--sizes", "3,1", "--repeat", "1"]) == 0
    assert seen[-1]["sizes"] == [3, 1]
    assert main(["bench", str(root), "--cases", "4", "--sizes", "1,2"]) == 2
    assert len(seen) == 2


def test_ahc_generation_count_does_not_affect_abc_bench(tmp_path):
    root = create_workspace(
        tmp_path / "problem", url="https://atcoder.jp/contests/abc001/tasks/abc001_1"
    )
    assert main(["bench", str(root), "--cases", "3"]) == 2
    assert not (root / ".ac" / "runs").exists()
