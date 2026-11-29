"""Run AHC generation, scoring, and interactive tests through real bounded processes."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from atcoder_env import ahc_harness
from atcoder_env.ahc_harness import benchmark_ahc, stress_ahc
from atcoder_env.config import Config
from atcoder_env.official_corpus import OfficialCorpus
from atcoder_env.runner import RunResult

URL = "https://atcoder.jp/contests/ahc073/tasks/ahc073_a"
DIGEST = "a" * 64


def executable(path: Path, source: str) -> Path:
    path.write_text(f"#!{sys.executable}\n" + source, encoding="utf-8")
    path.chmod(0o755)
    return path


def workspace(tmp_path: Path, monkeypatch, *, interactive: bool = False):
    root = tmp_path / "problem"
    root.mkdir()
    (root / "main.py").write_text("print(input())\n", encoding="utf-8")
    (root / "brute.py").write_text(
        "raise RuntimeError('Oracle must never run')\n", encoding="utf-8"
    )
    (root / "cases.py").write_text(
        "raise RuntimeError('cases.py must never load')\n", encoding="utf-8"
    )
    config = Config(root=root, url=URL, timeout=1.0)
    tool_root = tmp_path / "tools"
    tool_root.mkdir()
    calls = tool_root / "generator-calls.txt"
    gen = executable(
        tool_root / "gen",
        "import pathlib, sys\n"
        "seeds = pathlib.Path(sys.argv[1]).read_text().splitlines()\n"
        f"with pathlib.Path({str(calls)!r}).open('a') as log:\n"
        "    log.write(','.join(seeds) + '\\n')\n"
        "output = pathlib.Path(sys.argv[sys.argv.index('--dir') + 1])\n"
        "output.mkdir()\n"
        "for i, seed in enumerate(seeds):\n"
        "    (output / f'{i:04d}.txt').write_text(seed + '\\n')\n",
    )
    vis = executable(
        tool_root / "vis",
        "import pathlib, sys\n"
        "expected = pathlib.Path(sys.argv[1]).read_text().strip()\n"
        "actual = pathlib.Path(sys.argv[2]).read_text().strip()\n"
        "pathlib.Path('vis.html').write_text('<p>official visualization</p>')\n"
        "if actual != expected:\n"
        "    print('Invalid output')\n"
        "    print('Score = 0')\n"
        "else:\n"
        "    print('Score = ' + expected)\n",
    )
    tester = None
    if interactive:
        tester = executable(
            tool_root / "tester",
            "import subprocess, sys\n"
            "data = sys.stdin.read()\n"
            "process = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)\n"
            "output, _ = process.communicate(data.splitlines()[0] + '\\n')\n"
            "sys.stdout.write(output)\n"
            "print('Score = 999', file=sys.stderr)\n"
            "# Deliberately ignore the solver return code, like some official testers.\n",
        )
    tools = SimpleNamespace(
        gen=gen,
        vis=vis,
        tester=tester,
        interactive=interactive,
        archive_sha256=DIGEST,
        source_url="https://img.atcoder.jp/ahc073/tools.zip",
    )
    monkeypatch.setattr(ahc_harness, "load_tools", lambda _: tools)
    return config, tools, calls


def latest(config: Config, kind: str):
    session = sorted((config.root / ".ac" / "runs").glob(f"*-{kind}-*"))[-1]
    return session, json.loads((session / "summary.json").read_text())


def test_generated_benchmark_uses_seed_list_indices_and_reuses_inputs(tmp_path, monkeypatch):
    config, _, calls = workspace(tmp_path, monkeypatch)
    assert benchmark_ahc(config, cases=2, repeat=2, seed=40) == 0
    session, summary = latest(config, "bench")
    assert calls.read_text().splitlines() == ["40", "41"]
    assert summary["completed"] is True
    assert summary["passed"] == 4
    assert [row["seed"] for row in summary["rows"]] == [40, 40, 41, 41]
    assert summary["scores"] == {"count": 4, "sum": 162, "mean": 40.5, "min": 40, "max": 41}
    assert (session / "size-1-run-1" / "input.txt").read_text() == "40\n"
    assert (session / "size-2-run-2" / "vis.html").is_file()
    assert (session / "benchmark.csv").read_text().count("\n") == 5


def test_valid_zero_score_is_success(tmp_path, monkeypatch):
    config, _, _ = workspace(tmp_path, monkeypatch)
    assert stress_ahc(config, max_examples=1, seed=0) == 0
    _, summary = latest(config, "stress")
    assert summary["status"] == "PASS"
    assert summary["scores"]["sum"] == 0
    assert summary["passed"] == 1


def test_zero_exit_invalid_output_is_wa_and_saves_debug_failure(tmp_path, monkeypatch):
    config, _, calls = workspace(tmp_path, monkeypatch)
    (config.root / "main.py").write_text("print('INVALID')\n", encoding="utf-8")
    assert stress_ahc(config, max_examples=3, seed=20) == 1
    session, summary = latest(config, "stress")
    assert calls.read_text().splitlines() == ["20"]
    assert summary["status"] == "FAIL"
    assert summary["scores"]["count"] == 0
    result = json.loads((session / "failure" / "result.json").read_text())
    assert result["verdict"] == "WA"
    assert result["judge"]["returncode"] == 0
    assert result["score"] == 0
    assert (session / "failure" / "judge.stdout.txt").read_text() == "Invalid output\nScore = 0\n"
    assert (session / "failure" / "input.txt").read_text() == "20\n"


def test_interactive_solver_uses_tester_and_visualizer_not_tester_stderr(tmp_path, monkeypatch):
    config, _, _ = workspace(tmp_path, monkeypatch, interactive=True)
    (config.root / "main.py").write_text(
        "import sys\nprint(input(), flush=True)\nprint('Solver diagnostic', file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert benchmark_ahc(config, cases=1, repeat=1, seed=0) == 0
    session, summary = latest(config, "bench")
    assert summary["scores"]["sum"] == 0
    result = json.loads((session / "size-1-run-1" / "result.json").read_text())
    assert result["interactive"] is True
    assert "Solver diagnostic" in result["tester"]["stderr"]
    assert "Score = 999" in result["tester"]["stderr"]
    assert result["score"] == 0
    assert (
        json.loads((session / "size-1-run-1" / "solver-exit.json").read_text())["returncode"] == 0
    )


def test_tester_ignoring_solver_nonzero_exit_still_reports_re(tmp_path, monkeypatch):
    config, _, _ = workspace(tmp_path, monkeypatch, interactive=True)
    (config.root / "main.py").write_text(
        "import sys\nprint(input(), flush=True)\nsys.exit(7)\n", encoding="utf-8"
    )
    assert stress_ahc(config, max_examples=1, seed=2) == 1
    session, _ = latest(config, "stress")
    result = json.loads((session / "failure" / "result.json").read_text())
    assert result["verdict"] == "RE"
    assert result["solution"]["returncode"] == 7
    assert result["tester"]["returncode"] == 0


def test_interactive_timeout_is_bounded_and_saved(tmp_path, monkeypatch):
    config, _, _ = workspace(tmp_path, monkeypatch, interactive=True)
    config.timeout = 0.15
    (config.root / "main.py").write_text("import time\ninput()\ntime.sleep(30)\n", encoding="utf-8")
    assert stress_ahc(config, max_examples=1, seed=3) == 1
    session, summary = latest(config, "stress")
    assert summary["rows"][0]["verdict"] == "TLE"
    result = json.loads((session / "failure" / "result.json").read_text())
    assert result["solution"]["elapsed_seconds"] < 3


def test_malformed_judge_output_is_tool_error_not_success(tmp_path, monkeypatch):
    config, tools, _ = workspace(tmp_path, monkeypatch)
    executable(tools.vis, "print('Score = NaN')\n")
    assert benchmark_ahc(config, cases=2, repeat=1, seed=0) == 2
    session, summary = latest(config, "bench")
    assert summary["status"] == "ERROR"
    assert summary["tool_errors"] == 1
    assert summary["evaluations"] == 1
    assert (session / "size-1-run-1" / "judge.stdout.txt").is_file()


def test_generator_failure_saves_error_without_claiming_a_pass(tmp_path, monkeypatch):
    config, tools, _ = workspace(tmp_path, monkeypatch)
    executable(tools.gen, "raise RuntimeError('bad generator')\n")
    assert stress_ahc(config, max_examples=1, seed=0) == 2
    session, summary = latest(config, "stress")
    assert summary["status"] == "ERROR"
    assert summary["evaluations"] == 0
    assert "Official generator failed" in summary["error"]
    assert (session / "generation" / "seed-0" / "generator.stderr.txt").is_file()


def test_existing_sizes_select_exact_corpus_inputs(tmp_path, monkeypatch):
    config, _, calls = workspace(tmp_path, monkeypatch)
    corpus = OfficialCorpus(
        config.root,
        URL,
        "https://img.atcoder.jp/ahc073/tools.zip",
        DIGEST,
        2,
        False,
        f".ac/official-inputs/{DIGEST}",
    )
    folder = config.root / corpus.folder
    folder.mkdir(parents=True)
    (folder / "0001.txt").write_text("123\n", encoding="utf-8")
    (folder / "0002.txt").write_text("456\n", encoding="utf-8")
    (config.root / "constraints.toml").write_text(corpus.to_toml(), encoding="utf-8")
    assert benchmark_ahc(config, sizes=[2], cases=10, repeat=1, seed=999) == 0
    session, summary = latest(config, "bench")
    assert not calls.exists()
    assert summary["input_source"] == "official_corpus"
    assert summary["rows"][0]["seed"] is None
    assert summary["scores"]["sum"] == 456
    assert (session / "size-2-run-1" / "input.txt").read_text() == "456\n"


@pytest.mark.parametrize("seed", [-1, 2**64, 2**64 - 1])
def test_seed_range_rejected_before_any_execution(tmp_path, monkeypatch, seed):
    config, _, calls = workspace(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="unsigned 64-bit"):
        benchmark_ahc(config, cases=2, repeat=1, seed=seed)
    assert not calls.exists()


def test_visualizer_accepts_only_one_score_line():
    result = RunResult(["vis"], 0, "Score = 1\nScore = 2\n", "", 0.01, "ok")
    assert ahc_harness._score(result)[0] == "TOOL_ERROR"


def test_stress_budget_exhaustion_is_incomplete_and_nonzero(tmp_path, monkeypatch):
    config, _, calls = workspace(tmp_path, monkeypatch)
    clock = iter([0.0, 2.0])
    monkeypatch.setattr(ahc_harness, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    assert stress_ahc(config, max_examples=2, seed=0, budget=1.0) == 2
    session, summary = latest(config, "stress")
    assert summary["status"] == "INCOMPLETE"
    assert summary["completed"] is False
    assert summary["stop_reason"] == "budget"
    assert summary["evaluations"] == 1
    assert calls.read_text().splitlines() == ["0"]
    assert (session / "results.csv").is_file()


def test_score_report_matches_and_is_saved_with_ordinary_debug_output(tmp_path, monkeypatch):
    import csv

    config, _, _ = workspace(tmp_path, monkeypatch)
    (config.root / "main.py").write_text(
        "import sys\n"
        "value = input()\n"
        "print(value)\n"
        "print('AC_SCORE=-1', file=sys.stderr)\n"
        "print('diagnostic', file=sys.stderr)\n"
        "print('AC_SCORE=' + value, file=sys.stderr)\n"
        "print('12345', file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert stress_ahc(config, max_examples=2, seed=0) == 0
    session, summary = latest(config, "stress")
    assert summary["score_checks"] == {
        "match": 2,
        "mismatch": 0,
        "not_reported": 0,
        "invalid": 0,
        "not_checked": 0,
    }
    assert summary["passed"] == summary["official_passed"] == 2
    result = json.loads((session / "size-1-run-1" / "result.json").read_text())
    assert result["score"] == result["internal_score"] == 0
    assert result["score_difference"] == 0
    assert result["score_match"] is True
    assert "diagnostic" in (session / "size-1-run-1" / "stderr.txt").read_text()
    with (session / "results.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["score_match"] == "True"
    assert rows[1]["internal_score"] == "1"


def test_stress_score_mismatch_keeps_official_ac_and_saves_debug_failure(tmp_path, monkeypatch):
    from atcoder_env.debug_artifacts import find_latest_failures

    config, _, calls = workspace(tmp_path, monkeypatch)
    (config.root / "main.py").write_text(
        "import sys\nprint(input())\nprint('AC_SCORE=19', file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert stress_ahc(config, max_examples=3, seed=20) == 1
    session, summary = latest(config, "stress")
    assert calls.read_text().splitlines() == ["20"]
    assert summary["status"] == "FAIL"
    assert summary["stop_reason"] == "score_mismatch"
    assert summary["passed"] == 0
    assert summary["failed"] == summary["official_passed"] == 1
    assert summary["scores"]["sum"] == 20
    result = json.loads((session / "failure" / "result.json").read_text())
    assert result["verdict"] == "AC"
    assert result["score"] == 20
    assert result["internal_score"] == 19
    assert result["score_difference"] == -1
    assert result["score_match"] is False
    failures = find_latest_failures(config.root)
    assert len(failures) == 1
    assert failures[0].verdict == "SCORE_MISMATCH"
    assert failures[0].input_path == session / "failure" / "input.txt"


def test_bench_score_mismatch_does_not_stop_following_cases(tmp_path, monkeypatch):
    import csv

    from atcoder_env.debug_artifacts import find_latest_failures

    config, _, calls = workspace(tmp_path, monkeypatch)
    (config.root / "main.py").write_text(
        "import sys\nprint(input())\nprint('AC_SCORE=21', file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert benchmark_ahc(config, cases=3, repeat=2, seed=20) == 1
    session, summary = latest(config, "bench")
    assert calls.read_text().splitlines() == ["20", "21", "22"]
    assert summary["completed"] is True
    assert summary["status"] == "FAIL"
    assert summary["evaluations"] == summary["official_passed"] == 6
    assert summary["passed"] == 2
    assert summary["failed"] == 4
    assert summary["score_checks"]["mismatch"] == 4
    with (session / "benchmark.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["score_difference"] for r in rows] == ["1", "1", "0", "0", "-1", "-1"]
    assert rows[0]["status"] == "score_mismatch"
    failures = find_latest_failures(config.root)
    assert len(failures) == 1
    assert failures[0].verdict == "SCORE_MISMATCH"
    assert failures[0].input_path == session / "size-1-run-1" / "input.txt"


@pytest.mark.parametrize("token", ["", "NaN", "inf", "1e999", "42 debug"])
def test_invalid_report_stops_stress_with_error(tmp_path, monkeypatch, token):
    from atcoder_env.debug_artifacts import find_latest_failures

    config, _, calls = workspace(tmp_path, monkeypatch)
    (config.root / "main.py").write_text(
        f"import sys\nprint(input())\nprint({'AC_SCORE=' + token!r}, file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert stress_ahc(config, max_examples=2, seed=20) == 2
    session, summary = latest(config, "stress")
    assert calls.read_text().splitlines() == ["20"]
    assert summary["status"] == "ERROR"
    assert summary["stop_reason"] == "score_error"
    assert summary["score_errors"] == 1
    result = json.loads((session / "failure" / "result.json").read_text())
    assert result["verdict"] == "AC"
    assert result["score_check"] == "invalid"
    assert result["score_match"] is None
    assert find_latest_failures(config.root)[0].verdict == "SCORE_ERROR"


def test_interactive_score_uses_solver_marker_not_tester_score(tmp_path, monkeypatch):
    config, _, _ = workspace(tmp_path, monkeypatch, interactive=True)
    (config.root / "main.py").write_text(
        "import sys\nprint(input(), flush=True)\nprint('AC_SCORE=5', file=sys.stderr)\n",
        encoding="utf-8",
    )
    assert benchmark_ahc(config, cases=1, repeat=1, seed=5) == 0
    session, summary = latest(config, "bench")
    assert summary["score_checks"]["match"] == 1
    result = json.loads((session / "size-1-run-1" / "result.json").read_text())
    assert result["score"] == result["internal_score"] == 5
    assert "Score = 999" in result["tester"]["stderr"]


@pytest.mark.parametrize(
    ("stderr", "verdict", "official", "state", "match", "difference"),
    [
        ("42\n", "AC", 42, "not_reported", None, None),
        ("AC_SCORE=0.25\n", "AC", 0.25, "match", True, 0),
        ("AC_SCORE=1e-3\n", "AC", 0.002, "mismatch", False, -0.001),
        ("AC_SCORE=9007199254740993\n", "AC", 9007199254740992, "mismatch", False, 1),
        ("AC_SCORE=0\n", "WA", 0, "not_checked", None, None),
        ("AC_SCORE=1\n", "TLE", None, "not_checked", None, None),
        ("AC_SCORE=42\nAC_SCORE=bad\n", "AC", 42, "invalid", None, None),
        ("AC_SCORE=bad\nAC_SCORE=42\n", "AC", 42, "match", True, 0),
    ],
)
def test_score_comparison_states(stderr, verdict, official, state, match, difference):
    result = ahc_harness._score_comparison(stderr, verdict, official)
    assert result["score_check"] == state
    assert result["score_match"] is match
    assert result["score_difference"] == difference


def test_fixed_evaluation_combines_official_and_generated_inputs(tmp_path, monkeypatch):
    from atcoder_env.evaluation import test_problem

    config, _, calls = workspace(tmp_path, monkeypatch)
    corpus = OfficialCorpus(
        config.root,
        URL,
        "https://img.atcoder.jp/ahc073/tools.zip",
        DIGEST,
        2,
        False,
        f".ac/official-inputs/{DIGEST}",
    )
    folder = config.root / corpus.folder
    folder.mkdir(parents=True)
    (folder / "0001.txt").write_text("123\n", encoding="utf-8")
    (folder / "0002.txt").write_text("456\n", encoding="utf-8")
    (config.root / "constraints.toml").write_text(corpus.to_toml(), encoding="utf-8")
    assert test_problem(config, heuristic=True, cases=1, gen=2, seed=40, track=False) == 0
    session, summary = latest(config, "test")
    assert summary["dataset_count"] == summary["passed"] == 3
    assert summary["scores"]["sum"] == 123 + 40 + 41
    assert calls.read_text().splitlines() == ["40", "41"]
    assert (session / "001-official-0001" / "vis.html").is_file()
    assert (session / "002-generated-0001" / "input.txt").read_text() == "40\n"
