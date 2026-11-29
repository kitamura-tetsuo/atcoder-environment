"""Register fixed local evaluations with a separate MLflow tracking server."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from loguru import logger

from atcoder_env.artifacts import write_json
from atcoder_env.config import Config
from atcoder_env.external import task_parts


def tracking_uri(root: Path) -> str | None:
    value = os.environ.get("MLFLOW_TRACKING_URI")
    if value is not None:
        return value or None
    # This project-local setting also works in an already running dev container.
    for parent in (root, *root.parents):
        path = parent / ".ac" / "mlflow-tracking-uri"
        if path.is_file():
            return path.read_text(encoding="utf-8").strip() or None
    return None


def parse_parameters(values: list[str]) -> dict[str, str]:
    result = {}
    for item in values:
        key, sep, value = item.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", key) or not value:
            raise ValueError("--param requires KEY=VALUE (letters, digits, _, -, .)")
        if key in result or len(value) > 6000:
            raise ValueError(f"Duplicate or oversized experiment parameter: {key}")
        result[key] = value
    return result


class TrackingClient:
    def __init__(self, uri: str):
        parsed = urlparse(uri)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("MLFLOW_TRACKING_URI must point to an HTTP(S) tracking server")
        self.uri = uri.rstrip("/")
        self.http = requests.Session()

    def api(self, method, path, *, missing=False, **kwargs):
        response = self.http.request(
            method,
            self.uri + "/api/2.0/mlflow/" + path,
            timeout=(3, 30),
            **kwargs,
        )
        if missing and response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    def experiment(self, name):
        result = self.api(
            "GET", "experiments/get-by-name", missing=True, params={"experiment_name": name}
        )
        if result is not None:
            return result["experiment"]["experiment_id"]
        try:
            return self.api("POST", "experiments/create", json={"name": name})["experiment_id"]
        except requests.HTTPError as error:
            # Concurrent evaluations can create the same experiment.
            if error.response is not None and error.response.status_code in {400, 409}:
                result = self.api(
                    "GET", "experiments/get-by-name", params={"experiment_name": name}
                )
                return result["experiment"]["experiment_id"]
            raise

    def upload(self, artifact_uri, relative, path):
        prefix = "mlflow-artifacts:/"
        if not artifact_uri.startswith(prefix):
            raise ValueError("MLflow server must use proxied artifacts (--serve-artifacts)")
        destination = artifact_uri[len(prefix) :].strip("/") + "/" + relative
        with path.open("rb") as stream:
            response = self.http.put(
                self.uri + "/api/2.0/mlflow-artifacts/artifacts/" + quote(destination, safe="/"),
                data=stream,
                timeout=(3, 120),
            )
        response.raise_for_status()


def _metrics(summary: dict) -> dict:
    metrics = {
        key: summary.get(key)
        for key in (
            "dataset_count",
            "unique_inputs",
            "evaluations",
            "passed",
            "official_passed",
            "failed",
            "errors",
            "pass_rate",
            "max_rss_kib",
        )
    }
    for field, prefix in (("scores", "score"), ("elapsed_seconds", "elapsed_seconds")):
        for key, value in summary[field].items():
            if field == "scores" and summary[field]["count"] == 0:
                continue
            metrics[f"{prefix}_{key}"] = value
    return {key: value for key, value in metrics.items() if value is not None}


def _parameters(config, session, summary):
    environment = json.loads((session / "environment.json").read_text(encoding="utf-8"))
    result = {
        "problem_url": config.url or "",
        "mode": summary["mode"],
        "dataset_sha256": summary.get("dataset_sha256", ""),
        "dataset_count": summary.get("dataset_count", 0),
        "requested_cases": summary["requested_cases"] or "all",
        "generated_cases": summary["generated_cases"],
        "seed": summary["seed"],
        "include_regression": summary["include_regression"],
        "solution": json.dumps(config.solution, ensure_ascii=False),
        "oracle": json.dumps(config.oracle, ensure_ascii=False),
        "timeout": config.timeout,
        "memory_limit_mib": config.memory_limit_mib,
        "oracle_timeout": config.oracle_timeout,
        "oracle_memory_limit_mib": config.oracle_memory_limit_mib,
        "comparison": config.comparison,
        "output_limit": config.output_limit,
        "archive_sha256": summary.get("archive_sha256", ""),
    }
    for key, value in environment["source_sha256"].items():
        # Source paths can contain characters disallowed in MLflow keys.
        result["source_sha256." + re.sub(r"[^A-Za-z0-9_./-]", "_", key)] = value
    result.update({"param." + key: value for key, value in summary["parameters"].items()})
    return [{"key": key, "value": str(value)} for key, value in result.items()]


def record_experiment(config: Config, session: Path, summary: dict) -> bool:
    """Preserve local artifacts even if remote tracking fails; never hide that failure."""
    uri = tracking_uri(config.root)
    if not uri:
        return True
    client = None
    run_id = None
    try:
        client = TrackingClient(uri)
        problem = task_parts(config.url)[1] if config.url else config.root.name
        experiment_id = client.experiment(problem)
        now = int(time.time() * 1000)
        environment = json.loads((session / "environment.json").read_text(encoding="utf-8"))
        started = int(datetime.fromisoformat(environment["created_at"]).timestamp() * 1000)
        run = client.api(
            "POST",
            "runs/create",
            json={
                "experiment_id": experiment_id,
                "start_time": started,
                "run_name": summary["run_name"] or session.name,
                "tags": [
                    {"key": "ac.session", "value": session.name},
                    {"key": "ac.status", "value": summary["status"]},
                    {"key": "ac.dataset_sha256", "value": summary.get("dataset_sha256", "")},
                ],
            },
        )["run"]["info"]
        run_id = run["run_id"]
        params = _parameters(config, session, summary)
        metrics = [
            {"key": key, "value": value, "timestamp": now, "step": 0}
            for key, value in _metrics(summary).items()
        ]
        for offset in range(0, max(1, len(params)), 100):
            client.api(
                "POST",
                "runs/log-batch",
                json={
                    "run_id": run_id,
                    "params": params[offset : offset + 100],
                    "metrics": metrics if offset == 0 else [],
                },
            )
        series = []
        for index, row in enumerate(summary["rows"], 1):
            values = {
                "case_passed": int(row["verdict"] == "AC" and row["status"] == "ok"),
                "case_elapsed_seconds": row["elapsed_seconds"],
                "case_max_rss_kib": row["max_rss_kib"],
                "case_score": row["score"] if row["verdict"] == "AC" else None,
            }
            series.extend(
                {"key": key, "value": value, "timestamp": now, "step": index}
                for key, value in values.items()
                if value is not None
            )
        for offset in range(0, len(series), 500):
            client.api(
                "POST",
                "runs/log-batch",
                json={
                    "run_id": run_id,
                    "metrics": series[offset : offset + 500],
                },
            )
        artifact_uri = run["artifact_uri"]
        for filename in ("summary.json", "dataset.json", "results.csv", "environment.json"):
            path = session / filename
            if path.is_file():
                client.upload(artifact_uri, filename, path)
        for path in sorted((session / "sources").rglob("*")):
            if path.is_file():
                client.upload(artifact_uri, path.relative_to(session).as_posix(), path)
        # A single archive avoids hundreds of HTTP uploads for per-case evidence.
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(shutil.make_archive(str(Path(tmp) / "session"), "zip", session))
            client.upload(artifact_uri, "session.zip", archive)
        client.api(
            "POST",
            "runs/update",
            json={
                "run_id": run_id,
                "status": "FINISHED"
                if summary["completed"] and summary["status"] != "ERROR"
                else "FAILED",
                "end_time": int(time.time() * 1000),
            },
        )
        write_json(
            session / "mlflow.json",
            {
                "status": "logged",
                "experiment_id": experiment_id,
                "run_id": run_id,
                "artifact_uri": artifact_uri,
            },
        )
        logger.info("MLflow: experiment={}, run={}", problem, run_id)
        return True
    except (OSError, ValueError, KeyError, TypeError, requests.RequestException) as error:
        if client is not None and run_id is not None:
            try:
                client.api(
                    "POST",
                    "runs/update",
                    json={
                        "run_id": run_id,
                        "status": "FAILED",
                        "end_time": int(time.time() * 1000),
                    },
                )
            except (OSError, ValueError, requests.RequestException):
                pass
        write_json(
            session / "mlflow.json", {"status": "error", "run_id": run_id, "error": str(error)}
        )
        logger.error("MLflow registration failed; local evidence remains in {}: {}", session, error)
        return False
    finally:
        if client is not None:
            client.http.close()
