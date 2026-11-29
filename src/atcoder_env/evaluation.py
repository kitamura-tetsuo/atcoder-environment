"""Fixed evaluation suites for ordinary and heuristic AtCoder problems."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import statistics
from dataclasses import dataclass, replace
from pathlib import Path

from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import seed as hypothesis_seed
from loguru import logger

from atcoder_env.artifacts import new_session, save_case, write_json
from atcoder_env.config import Config, stress_memory_limits


@dataclass(frozen=True)
class EvaluationCase:
    name: str
    data: str
    source: str
    expected: str | None = None
    seed: int | None = None
    index: int | None = None

    def manifest(self) -> dict:
        return {
            "name": self.name,
            "input_source": self.source,
            "input_sha256": digest(self.data),
            "expected_sha256": digest(self.expected) if self.expected is not None else None,
            "seed": self.seed,
            "index": self.index,
        }


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _take(items: list, count: int | None) -> list:
    if count is None:
        return items
    if not 1 <= count <= len(items):
        raise ValueError(f"--cases must be in 1..{len(items)} for this distributed input set")
    return items[:count]


def _ordinary_cases(config: Config, count: int | None, include_regression: bool):
    folder = config.root / "test"
    paths = sorted(folder.glob("*.in"))
    # oj downloads use sample-N.in. Preserve the historical offline workspace convention.
    numbered = sorted(
        (path for path in paths if re.fullmatch(r"sample-\d+\.in", path.name)),
        key=lambda path: int(path.stem.split("-")[-1]),
    )
    manifest_path = config.root / ".ac" / "official-samples.json"
    if manifest_path.is_file():
        names = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (
            not isinstance(names, list)
            or not names
            or any(
                not isinstance(name, str) or Path(name).name != name or not name.endswith(".in")
                for name in names
            )
            or len(set(names)) != len(names)
        ):
            raise ValueError("Invalid official sample manifest; run ac download again")
        official = [folder / name for name in names]
        if any(not path.is_file() for path in official):
            raise ValueError("Distributed sample is missing; run ac download again")
        official.sort(
            key=lambda path: (0, int(path.stem.split("-")[-1]))
            if re.fullmatch(r"sample-\d+", path.stem)
            else (1, path.name)
        )
    else:
        official = numbered or paths
    selected = list(_take(official, count))
    if include_regression:
        selected += [path for path in paths if path not in official]
    for path in selected:
        output = path.with_suffix(".out")
        if not output.is_file():
            raise ValueError(f"Expected output missing: {output}")
        yield EvaluationCase(
            path.stem,
            path.read_text(encoding="utf-8"),
            "sample" if path in official else "regression",
            output.read_text(encoding="utf-8"),
        )


def _generated_ordinary(config: Config, count: int, seed: int):
    from atcoder_env.harness import case_module, serialized

    if not count:
        return
    generated = []
    with case_module(config.root) as module:

        @hypothesis_seed(seed)
        @settings(
            max_examples=count,
            phases=(Phase.generate,),
            database=None,
            deadline=None,
            suppress_health_check=[HealthCheck.too_slow],
        )
        @given(module.strategy())
        def collect(case):
            generated.append(serialized(module, case))

        collect()
    if not generated:
        raise ValueError("cases.py did not produce any generated inputs")
    if len(generated) < count:
        logger.warning(
            "Generator exhausted after {} examples; repeating them deterministically to reach {}",
            len(generated),
            count,
        )
    for index in range(count):
        yield EvaluationCase(
            f"generated-{index + 1:04d}",
            generated[index % len(generated)],
            "generated",
            seed=seed,
            index=index + 1,
        )


def _heuristic_cases(config, session, tools, count, gen, seed):
    from atcoder_env.ahc_harness import _generate, _seed_range
    from atcoder_env.external import task_parts
    from atcoder_env.official_corpus import OfficialCorpus

    if gen:
        _seed_range(seed, gen)
    try:
        corpus = OfficialCorpus.from_toml(config.root / "constraints.toml")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(
            "Distributed AHC inputs unavailable; run ac prepare or ac constraints"
        ) from error
    if corpus.archive_sha256 != tools.archive_sha256 or task_parts(corpus.url) != task_parts(
        config.url or ""
    ):
        raise ValueError("Official corpus and built tools differ; run ac prepare again")
    for index in _take(list(range(1, corpus.count + 1)), count):
        yield EvaluationCase(
            f"official-{index:04d}",
            corpus.serialize(index),
            "official_corpus",
            index=index,
        )
    for offset in range(gen):
        case_seed = seed + offset
        yield EvaluationCase(
            f"generated-{offset + 1:04d}",
            _generate(tools, session, case_seed),
            "official_generator",
            seed=case_seed,
            index=offset + 1,
        )


def _ordinary_row(config, session, directory, case):
    from atcoder_env.harness import execute, judge, show_failure

    expected = case.expected
    oracle = None
    if expected is None:
        oracle = execute(config, case.data, oracle=True)
        if oracle.status != "ok":
            verdict = "ORACLE_" + judge(config, oracle, "")
            save_case(
                session,
                directory,
                input_data=case.data,
                actual=oracle,
                oracle=oracle,
                verdict=verdict,
                details={"stage": "oracle", **case.manifest()},
            )
            logger.error("{}: {}", case.name, verdict)
            return {
                "verdict": verdict,
                "status": "oracle_error",
                "elapsed_seconds": None,
                "max_rss_kib": None,
                "score": None,
            }
        expected = oracle.stdout
    result = execute(config, case.data)
    verdict = judge(config, result, expected)
    save_case(
        session,
        directory,
        input_data=case.data,
        actual=result,
        expected=expected,
        oracle=oracle,
        verdict=verdict,
        details=case.manifest(),
    )
    logger.info("{}: {} ({:.4f}s)", case.name, verdict, result.elapsed_seconds)
    if verdict != "AC":
        show_failure(result, expected)
    return {
        "verdict": verdict,
        "status": "ok" if verdict == "AC" else verdict,
        "elapsed_seconds": result.elapsed_seconds,
        "max_rss_kib": result.max_rss_kib,
        "score": None,
        "reference_sha256": digest(expected),
    }


def _stats(values: list) -> dict:
    return {
        "count": len(values),
        "sum": sum(values),
        "mean": statistics.fmean(values) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
    }


def _write_results(session, rows, metadata, *, status, completed):
    passed = sum(row["verdict"] == "AC" and row["status"] == "ok" for row in rows)
    official_passed = sum(row["verdict"] == "AC" for row in rows)
    errors = sum(
        row["verdict"].startswith("ORACLE_")
        or row["verdict"] == "TOOL_ERROR"
        or row["status"] == "score_error"
        for row in rows
    )
    rss = [row["max_rss_kib"] for row in rows if row["max_rss_kib"] is not None]
    summary = {
        **metadata,
        "kind": "test",
        "status": status,
        "completed": completed,
        "evaluations": len(rows),
        "passed": passed,
        "official_passed": official_passed,
        "failed": len(rows) - passed - errors,
        "errors": errors,
        "pass_rate": passed / len(rows) if rows else None,
        "scores": _stats(
            [r["score"] for r in rows if r["verdict"] == "AC" and r["score"] is not None]
        ),
        "elapsed_seconds": _stats(
            [r["elapsed_seconds"] for r in rows if r["elapsed_seconds"] is not None]
        ),
        "max_rss_kib": max(rss) if rss else None,
        "rows": rows,
        "cases": rows,
    }
    write_json(session / "summary.json", summary)
    fields = list(
        dict.fromkeys(
            [
                "name",
                "directory",
                "input_source",
                "input_sha256",
                "seed",
                "index",
                "verdict",
                "status",
                "score",
                "elapsed_seconds",
                "max_rss_kib",
                *(key for row in rows for key in row),
            ]
        )
    )
    with (session / "results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return summary


def test_problem(
    config: Config,
    *,
    heuristic: bool = False,
    cases: int | None = None,
    gen: int = 0,
    seed: int | None = None,
    include_regression: bool = False,
    name: str | None = None,
    params: dict | None = None,
    track: bool = True,
) -> int:
    """Evaluate a fixed input suite without early termination on wrong answers."""
    from atcoder_env.experiments import record_experiment

    if gen < 0:
        raise ValueError("gen must be nonnegative")
    seed = config.seed if seed is None else seed
    memory, oracle_memory = stress_memory_limits(config)
    config = replace(config, memory_limit_mib=memory, oracle_memory_limit_mib=oracle_memory)
    tools = None
    if heuristic:
        if include_regression:
            raise ValueError("--regression is for ordinary problems")
        from atcoder_env.ahc_harness import _evaluate, load_tools

        tools = load_tools(config)
    session = new_session(config, "test")
    rows = []
    metadata = {
        "mode": "ahc" if heuristic else "abc",
        "seed": seed,
        "requested_cases": cases,
        "generated_cases": gen,
        "include_regression": include_regression,
        "run_name": name,
        "parameters": params or {},
    }
    if tools is not None:
        metadata["archive_sha256"] = tools.archive_sha256
        metadata["interactive"] = tools.interactive
    status, code, completed = "ERROR", 2, False
    interrupted = False
    try:
        if heuristic:
            inputs = list(_heuristic_cases(config, session, tools, cases, gen, seed))
        else:
            inputs = list(_ordinary_cases(config, cases, include_regression))
            inputs.extend(_generated_ordinary(config, gen, seed))
        if not inputs:
            raise ValueError("No test/*.in files found. Use ac download or add input/output pairs.")
        manifest = [case.manifest() for case in inputs]
        dataset_sha = digest(
            json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        )
        metadata.update(
            dataset_sha256=dataset_sha,
            dataset_count=len(inputs),
            unique_inputs=len({case["input_sha256"] for case in manifest}),
        )
        write_json(
            session / "dataset.json",
            {
                "sha256": dataset_sha,
                "count": len(inputs),
                "cases": manifest,
            },
        )
        logger.info("Evaluation dataset: {} cases, SHA-256 {}", len(inputs), dataset_sha)
        for index, case in enumerate(inputs, 1):
            directory = f"{index:03d}-{case.name}"
            if heuristic:
                row = _evaluate(
                    config,
                    tools,
                    session,
                    directory,
                    case.data,
                    {
                        "size": case.index,
                        "case_index": case.index,
                        "seed": case.seed,
                        "attempt": 1,
                        "pattern": "default",
                        "input_source": case.source,
                    },
                )
            else:
                row = _ordinary_row(config, session, directory, case)
            rows.append({**case.manifest(), "directory": directory, **row})
        completed = True
        if any(
            row["verdict"].startswith("ORACLE_")
            or row["verdict"] == "TOOL_ERROR"
            or row["status"] == "score_error"
            for row in rows
        ):
            status, code = "ERROR", 2
        elif any(row["verdict"] != "AC" or row["status"] != "ok" for row in rows):
            status, code = "FAIL", 1
        else:
            status, code = "PASS", 0
    except KeyboardInterrupt:
        interrupted = True
        status, code = "INTERRUPTED", 130
    except (OSError, ValueError, TypeError) as error:
        metadata["error"] = str(error)
        logger.error("Evaluation failed: {}", error)
        raise
    finally:
        summary = _write_results(session, rows, metadata, status=status, completed=completed)
        logger.info(
            "{}: {} / {} passed; artifacts: {}", status, summary["passed"], len(rows), session
        )
        if track and not interrupted and not record_experiment(config, session, summary):
            code = 2
    return code
