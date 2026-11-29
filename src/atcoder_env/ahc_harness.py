"""Generate, validate, and score AHC solutions with each contest's official tools."""

from __future__ import annotations

import csv
import json
import math
import re
import shutil
import statistics
import sys
import time
from dataclasses import replace
from pathlib import Path

from loguru import logger

from atcoder_env.ahc_tools import OfficialTools, load_tools
from atcoder_env.artifacts import new_session, save_case, write_json
from atcoder_env.config import Config
from atcoder_env.external import task_parts
from atcoder_env.official_corpus import MAX_INPUT_BYTES, OfficialCorpus
from atcoder_env.runner import RunResult, run_program

MAX_SEED = 2**64 - 1
TOOL_TIMEOUT = 30.0
TOOL_MEMORY_MIB = 2048
TOOL_OUTPUT_LIMIT = 4 * 1024 * 1024
SCORE_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SCORE_LINE = re.compile(rf"Score\s*=\s*({SCORE_NUMBER})\s*", re.IGNORECASE)
INTERNAL_SCORE_PREFIX = "AC_SCORE="
SCORE_CHECK_STATES = ("match", "mismatch", "not_reported", "invalid", "not_checked")
EXECUTION_VERDICTS = {
    "timeout": "TLE",
    "runtime_error": "RE",
    "memory_limit": "MLE",
    "output_limit": "OLE",
}


def _parse_numeric_score(token: str) -> int | float:
    if re.fullmatch(SCORE_NUMBER, token) is None:
        raise ValueError("invalid numeric score")
    score = int(token) if re.fullmatch(r"[+-]?\d+", token) else float(token)
    if not math.isfinite(score):
        raise ValueError("non-finite score")
    return score


def _score_comparison(stderr: str, verdict: str, official: int | float | None) -> dict:
    """Read the last explicit solver score; never interpret ordinary debug output."""
    comparison = {
        "internal_score": None,
        "score_difference": None,
        "score_match": None,
        "score_check": "not_reported",
        "score_diagnostic": None,
    }
    token = None
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith(INTERNAL_SCORE_PREFIX):
            token = line[len(INTERNAL_SCORE_PREFIX) :].strip()
    if token is None:
        return comparison
    try:
        internal = _parse_numeric_score(token)
    except (ValueError, OverflowError):
        comparison.update(
            score_check="invalid",
            score_diagnostic=f"Invalid AC_SCORE value: {token[:200]!r}; expected a finite number",
        )
        return comparison
    comparison["internal_score"] = internal
    if verdict != "AC" or official is None:
        comparison["score_check"] = "not_checked"
        return comparison
    match = internal == official
    difference = internal - official
    comparison.update(
        score_difference=difference
        if isinstance(difference, int) or math.isfinite(difference)
        else None,
        score_match=match,
        score_check="match" if match else "mismatch",
        score_diagnostic=None
        if match
        else f"Internal score {internal} != official score {official}",
    )
    return comparison


def _score(result: RunResult) -> tuple[str, int | float | None, str | None]:
    """Treat diagnostics as invalid output even when the visualizer exits successfully."""
    if result.status != "ok":
        return "TOOL_ERROR", None, f"Official visualizer failed: {result.status}"
    scores: list[int | float] = []
    diagnostics = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        match = SCORE_LINE.fullmatch(line)
        if match is None:
            diagnostics.append(line)
            continue
        token = match[1]
        try:
            score = _parse_numeric_score(token)
        except (ValueError, OverflowError):
            return "TOOL_ERROR", None, "Official visualizer returned a non-finite score"
        scores.append(score)
    if len(scores) != 1:
        return "TOOL_ERROR", None, "Official visualizer must return exactly one finite Score line"
    if result.stderr.strip():
        diagnostics.append(result.stderr.strip())
    if diagnostics:
        return "WA", scores[0], "\n".join(diagnostics)
    return "AC", scores[0], None


def _save_tool(folder: Path, name: str, result: RunResult) -> None:
    (folder / f"{name}.stdout.txt").write_text(result.stdout, encoding="utf-8")
    (folder / f"{name}.stderr.txt").write_text(result.stderr, encoding="utf-8")
    write_json(folder / f"{name}.json", result.to_dict())


def _generate(tools: OfficialTools, session: Path, seed: int) -> str:
    folder = session / "generation" / f"seed-{seed}"
    folder.mkdir(parents=True)
    seeds = folder / "seeds.txt"
    seeds.write_text(f"{seed}\n", encoding="utf-8")
    output = folder / "in"
    result = run_program(
        [str(tools.gen), str(seeds), "--dir", str(output)],
        "",
        cwd=folder,
        timeout=TOOL_TIMEOUT,
        output_limit=TOOL_OUTPUT_LIMIT,
        memory_limit_mib=TOOL_MEMORY_MIB,
    )
    _save_tool(folder, "generator", result)
    if result.status != "ok":
        raise ValueError(f"Official generator failed ({result.status}); see {folder}")
    # Official generators name files by seed-list position, not by seed value.
    generated = output / "0000.txt"
    if (
        generated.is_symlink()
        or not generated.is_file()
        or generated.stat().st_size > MAX_INPUT_BYTES
    ):
        raise ValueError(f"Missing or oversized official generator input: {generated}")
    try:
        data = generated.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise ValueError(f"Official generator returned non-UTF-8 input: {generated}") from error
    if not data.strip() or "\x00" in data:
        raise ValueError(f"Official generator returned empty or invalid input: {generated}")
    return data


def _solver_result(
    config: Config, tools: OfficialTools, data: str, folder: Path
) -> tuple[RunResult, dict | None, str | None]:
    command = config.solution
    if tools.tester is not None:
        wrapper = Path(__file__).with_name("ahc_solver_wrapper.py").resolve()
        command = [
            str(tools.tester),
            sys.executable,
            str(wrapper),
            str(folder / "solver-exit.json"),
            *config.solution,
        ]
    actual = run_program(
        command,
        data,
        cwd=config.root,
        timeout=config.timeout,
        output_limit=config.output_limit,
        memory_limit_mib=config.memory_limit_mib or 512,
    )
    if tools.tester is None:
        return actual, None, None
    tester = actual.to_dict()
    status_file = folder / "solver-exit.json"
    if status_file.is_file():
        try:
            status = json.loads(status_file.read_text(encoding="utf-8"))
            code = status["returncode"]
            if type(code) is not int:
                raise ValueError("invalid return code")
        except (OSError, ValueError, KeyError, TypeError):
            return actual, tester, "Interactive solver exit-status record is invalid"
        if code != 0 and actual.status == "ok":
            actual = replace(
                actual,
                status="runtime_error",
                returncode=code,
                stderr=actual.stderr + (f"\n{status['error']}\n" if status.get("error") else ""),
            )
    elif actual.status == "ok":
        # A valid transcript alone cannot prove that the solver completed successfully.
        return actual, tester, "Official tester did not wait for a recorded solver exit status"
    return actual, tester, None


def _evaluate(
    config: Config,
    tools: OfficialTools,
    session: Path,
    name: str,
    data: str,
    metadata: dict,
) -> dict:
    folder = session / name
    folder.mkdir(parents=True)
    actual, tester, status_error = _solver_result(config, tools, data, folder)
    (folder / "input.txt").write_text(data, encoding="utf-8")
    (folder / "actual.txt").write_text(actual.stdout, encoding="utf-8")
    score = None
    detail = None
    judge_result = None
    if actual.status != "ok":
        verdict = EXECUTION_VERDICTS.get(actual.status, "RE")
    else:
        judge_result = run_program(
            [str(tools.vis), str(folder / "input.txt"), str(folder / "actual.txt")],
            "",
            cwd=folder,
            timeout=TOOL_TIMEOUT,
            output_limit=TOOL_OUTPUT_LIMIT,
            memory_limit_mib=TOOL_MEMORY_MIB,
        )
        _save_tool(folder, "judge", judge_result)
        verdict, score, detail = _score(judge_result)
        # Invalid transcripts remain WA even when a tester terminates its child early.
        if status_error is not None and verdict == "AC":
            verdict, detail = "TOOL_ERROR", status_error
    comparison = _score_comparison(actual.stderr, verdict, score)
    save_case(
        session,
        name,
        input_data=data,
        actual=actual,
        verdict=verdict,
        details={
            "mode": "ahc",
            "score": score,
            **comparison,
            "diagnostic": detail,
            "judge": judge_result.to_dict() if judge_result else None,
            "tester": tester,
            "interactive": tools.interactive,
            "archive_sha256": tools.archive_sha256,
            **metadata,
        },
    )
    status = actual.status
    if verdict == "WA":
        status = "wrong_answer"
    elif verdict == "TOOL_ERROR":
        status = "tool_error"
    elif verdict == "AC" and comparison["score_check"] in {"mismatch", "invalid"}:
        status = "score_mismatch" if comparison["score_check"] == "mismatch" else "score_error"
    row = {
        **metadata,
        "directory": name,
        "verdict": verdict,
        "status": status,
        "score": score,
        **comparison,
        "elapsed_seconds": actual.elapsed_seconds,
        "max_rss_kib": actual.max_rss_kib,
        "diagnostic": detail,
    }
    label = (
        f"seed {metadata['seed']}" if metadata["seed"] is not None else f"corpus {metadata['size']}"
    )
    logger.info(
        "{} run {}: {} score={}{} ({:.4f}s, RSS={} KiB)",
        label,
        metadata["attempt"],
        verdict,
        score,
        (
            f" internal_score={comparison['internal_score']} {comparison['score_check'].upper()}"
            if comparison["score_check"] != "not_reported"
            else ""
        ),
        actual.elapsed_seconds,
        actual.max_rss_kib,
    )
    if detail:
        logger.warning("Official judge: {}", detail[:2000])
    if comparison["score_check"] == "mismatch":
        logger.error(
            "{}; score_difference={} (internal - official)",
            comparison["score_diagnostic"],
            comparison["score_difference"],
        )
    elif comparison["score_check"] == "invalid":
        logger.error("{}", comparison["score_diagnostic"])
    return row


def _statistics(values: list[int | float]) -> dict:
    return {
        "count": len(values),
        "sum": sum(values),
        "mean": statistics.fmean(values) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
    }


def _write_summary(session: Path, rows: list[dict], metadata: dict, *, status: str) -> None:
    accepted = [row for row in rows if row["verdict"] == "AC"]
    passed = [row for row in accepted if row["status"] == "ok"]
    summary = {
        **metadata,
        "mode": "ahc",
        "status": status,
        "evaluations": len(rows),
        "passed": len(passed),
        "official_passed": len(accepted),
        "failed": sum(
            row["verdict"] not in {"AC", "TOOL_ERROR"} or row["status"] == "score_mismatch"
            for row in rows
        ),
        "tool_errors": sum(row["verdict"] == "TOOL_ERROR" for row in rows),
        "score_errors": sum(row["status"] == "score_error" for row in rows),
        "score_checks": {
            key: sum(row["score_check"] == key for row in rows) for key in SCORE_CHECK_STATES
        },
        "scores": _statistics([row["score"] for row in accepted]),
        "elapsed_seconds": _statistics([row["elapsed_seconds"] for row in rows]),
        "max_rss_kib": max((row["max_rss_kib"] or 0 for row in rows), default=0),
        "rows": rows,
    }
    write_json(session / "summary.json", summary)
    csv_name = "benchmark.csv" if metadata.get("kind") == "bench" else "results.csv"
    with (session / csv_name).open("w", encoding="utf-8", newline="") as stream:
        columns = [
            "size",
            "seed",
            "input_source",
            "attempt",
            "verdict",
            "status",
            "score",
            "internal_score",
            "score_difference",
            "score_match",
            "score_check",
            "score_diagnostic",
            "elapsed_seconds",
            "max_rss_kib",
            "directory",
        ]
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _positive(name: str, value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def _seed_range(seed: int, count: int) -> None:
    if type(seed) is not int or not 0 <= seed <= MAX_SEED or seed + count - 1 > MAX_SEED:
        raise ValueError(f"AHC seeds must be consecutive unsigned 64-bit integers (0..{MAX_SEED})")


def _run_suite(
    config: Config,
    *,
    kind: str,
    cases: int,
    repeat: int,
    seed: int,
    budget: float | None = None,
    corpus: OfficialCorpus | None = None,
    sizes: list[int] | None = None,
) -> int:
    _positive("cases", cases)
    _positive("repeat", repeat)
    if corpus is None:
        _seed_range(seed, cases)
    tools = load_tools(config)
    if corpus is not None and corpus.archive_sha256 != tools.archive_sha256:
        raise ValueError(
            "Official corpus and built tools differ; run ac prepare for this task again"
        )
    session = new_session(config, kind)
    rows: list[dict] = []
    started = time.monotonic()
    metadata = {
        "kind": kind,
        "seed": seed if corpus is None else None,
        "requested_cases": cases,
        "repeat": repeat,
        "budget": budget,
        "input_source": "official_generator" if corpus is None else "official_corpus",
        "archive_sha256": tools.archive_sha256,
        "source_url": tools.source_url,
        "interactive": tools.interactive,
        "completed": False,
        "stop_reason": None,
    }
    logger.info(
        "AHC {}: official generator/tester/visualizer; {} case(s), {} run(s) each",
        kind,
        cases,
        repeat,
    )
    logger.info(
        "AHC uses official scoring; brute-force comparison and input shrinking are disabled"
    )
    if tools.interactive:
        logger.info("Interactive timing/RSS includes the tester and solver process tree")
    if corpus is not None:
        logger.info(
            "Using saved official corpus indices {}; --seed does not affect these inputs", sizes
        )
    status = "PASS"
    result_code = 0
    try:
        for offset in range(cases):
            if budget is not None and rows and time.monotonic() - started >= budget:
                status = "INCOMPLETE"
                result_code = 2
                metadata["stop_reason"] = "budget"
                logger.info("AHC stress budget reached after {} evaluated case(s)", len(rows))
                break
            index = sizes[offset] if sizes is not None else offset + 1
            case_seed = seed + offset if corpus is None else None
            data = (
                _generate(tools, session, case_seed) if corpus is None else corpus.serialize(index)
            )
            for attempt in range(1, repeat + 1):
                name = f"size-{index}-run-{attempt}"
                row = _evaluate(
                    config,
                    tools,
                    session,
                    name,
                    data,
                    {
                        "size": index,
                        "case_index": index,
                        "seed": case_seed,
                        "attempt": attempt,
                        "pattern": "default",
                        "input_source": metadata["input_source"],
                    },
                )
                rows.append(row)
                if row["verdict"] != "AC" or row["status"] in {"score_mismatch", "score_error"}:
                    error = row["verdict"] == "TOOL_ERROR" or row["status"] == "score_error"
                    status = "ERROR" if error else "FAIL"
                    result_code = max(result_code, 2 if error else 1)
                    if kind == "stress" and row["verdict"] != "TOOL_ERROR":
                        shutil.copytree(session / name, session / "failure")
                    if kind == "stress" or error:
                        if row["status"] in {"score_mismatch", "score_error"}:
                            metadata["stop_reason"] = row["status"]
                        else:
                            metadata["stop_reason"] = "tool_error" if error else "failure"
                        break
                _write_summary(session, rows, metadata, status=status)
            if metadata["stop_reason"] is not None:
                break
        else:
            metadata["completed"] = True
            metadata["stop_reason"] = "exhausted"
    except (OSError, ValueError) as error:
        metadata["error"] = str(error)
        metadata["stop_reason"] = "tool_error"
        status, result_code = "ERROR", 2
        logger.error("AHC tools failed: {}", error)
    except BaseException as error:
        metadata["error"] = str(error) or type(error).__name__
        metadata["stop_reason"] = "interrupted"
        _write_summary(session, rows, metadata, status="ERROR")
        raise
    if not rows and result_code == 0:
        metadata["error"] = "No official AHC cases were evaluated"
        status, result_code = "ERROR", 2
    _write_summary(session, rows, metadata, status=status)
    scores = [row["score"] for row in rows if row["verdict"] == "AC"]
    if scores:
        stats = _statistics(scores)
        logger.info(
            "Valid AHC runs: {} / {}; scores sum={}, mean={:.3f}, min={}, max={}",
            len(scores),
            len(rows),
            stats["sum"],
            stats["mean"],
            stats["min"],
            stats["max"],
        )
    checks = {key: sum(row["score_check"] == key for row in rows) for key in SCORE_CHECK_STATES}
    if checks["not_reported"] != len(rows):
        logger.info(
            "Internal score checks: match={}, mismatch={}, not_reported={}, invalid={}, not_checked={}",
            checks["match"],
            checks["mismatch"],
            checks["not_reported"],
            checks["invalid"],
            checks["not_checked"],
        )
    logger.info("AHC results: {}", session / "summary.json")
    return result_code


def stress_ahc(config: Config, *, max_examples: int, seed: int, budget: float = 60.0) -> int:
    """Check consecutive official seeds, stopping at the first execution or score failure."""
    if not math.isfinite(budget) or budget <= 0:
        raise ValueError("budget must be a positive finite number")
    return _run_suite(config, kind="stress", cases=max_examples, repeat=1, seed=seed, budget=budget)


def benchmark_ahc(
    config: Config,
    *,
    cases: int = 10,
    repeat: int = 3,
    seed: int = 0,
    sizes: list[int] | None = None,
) -> int:
    """Score generated seeds or preserved one-based official corpus indices repeatedly."""
    corpus = None
    if sizes is not None:
        if not sizes or len(set(sizes)) != len(sizes):
            raise ValueError("AHC --sizes requires unique official corpus indices")
        try:
            corpus = OfficialCorpus.from_toml(config.root / "constraints.toml")
            if task_parts(corpus.url) != task_parts(config.url or ""):
                raise ValueError("Corpus belongs to a different task")
            for index in sizes:
                corpus._path(index)
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise ValueError(
                "AHC --sizes selects existing one-based official corpus indices. "
                "Run ac constraints to import the corpus, or use --cases for generated seeds. "
                f"{error}"
            ) from error
        cases = len(sizes)
    return _run_suite(
        config, kind="bench", cases=cases, repeat=repeat, seed=seed, corpus=corpus, sizes=sizes
    )
