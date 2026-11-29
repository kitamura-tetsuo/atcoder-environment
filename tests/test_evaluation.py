"""Exercise fixed ABC datasets, generated inputs, and experiment logging."""

import json
import shutil
from pathlib import Path

import pytest

from atcoder_env import experiments
from atcoder_env.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "pair-sum"


@pytest.fixture
def problem(tmp_path):
    root = tmp_path / "problem"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns(".ac", "__pycache__"))
    return root


def latest(root):
    return sorted((root / ".ac" / "runs").glob("*-test-*"))[-1]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_fixed_generated_dataset_and_reference_outputs(problem):
    args = ["test", str(problem), "--cases", "2", "--gen", "8", "--seed", "42", "--no-track"]
    assert main(args) == 0
    first = latest(problem)
    assert main(args) == 0
    second = latest(problem)
    manifest = read(first / "dataset.json")
    assert manifest == read(second / "dataset.json")
    summary = read(second / "summary.json")
    assert summary["dataset_count"] == summary["passed"] == 10
    assert summary["unique_inputs"] > 2
    assert summary["max_rss_kib"] > 0
    assert summary["rows"][2]["input_source"] == "generated"
    assert summary["rows"][2]["reference_sha256"]
    for row in summary["rows"]:
        path = row["directory"]
        assert (first / path / "input.txt").read_bytes() == (
            second / path / "input.txt"
        ).read_bytes()
        assert (first / path / "expected.txt").read_bytes() == (
            second / path / "expected.txt"
        ).read_bytes()


def test_default_is_distributed_and_regression_is_opt_in(problem):
    (problem / "test" / "regression-001.in").write_text("1 0\n0\n")
    (problem / "test" / "regression-001.out").write_text("999\n")
    assert main(["test", str(problem)]) == 0
    assert read(latest(problem) / "summary.json")["dataset_count"] == 3
    assert main(["test", str(problem), "--regression"]) == 1
    summary = read(latest(problem) / "summary.json")
    assert summary["dataset_count"] == 4
    assert summary["rows"][-1]["input_source"] == "regression"


def test_wrong_answer_does_not_stop_fixed_suite(problem):
    (problem / "main.py").write_text("print(-1)\n")
    assert main(["test", str(problem), "--gen", "5"]) == 1
    summary = read(latest(problem) / "summary.json")
    assert summary["completed"] is True
    assert summary["failed"] == summary["dataset_count"] == 8


def test_oracle_errors_are_not_solver_failures(problem):
    (problem / "brute.py").write_text("raise RuntimeError('broken oracle')\n")
    assert main(["test", str(problem), "--gen", "2"]) == 2
    summary = read(latest(problem) / "summary.json")
    assert summary["passed"] == 3
    assert summary["failed"] == 0
    assert summary["errors"] == 2
    assert summary["rows"][-1]["verdict"] == "ORACLE_RE"


def test_tracking_unavailable_preserves_local_result(problem, monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:1")
    assert main(["test", str(problem), "--cases", "1"]) == 2
    session = latest(problem)
    assert read(session / "summary.json")["passed"] == 1
    assert read(session / "mlflow.json")["status"] == "error"


def test_explicit_offline_mode_does_not_connect(problem, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Tracking must not run")

    monkeypatch.setattr(experiments, "record_experiment", forbidden)
    assert main(["test", str(problem), "--cases", "1", "--no-track"]) == 0
