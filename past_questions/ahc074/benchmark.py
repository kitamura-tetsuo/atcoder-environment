"""Deterministic synthetic benchmark and independent visibility verifier.

Usage: python benchmark.py --seeds 3
Output is logged to stdout and benchmark.log; CSV holds every run.
"""

import argparse
import csv
import random
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from loguru import logger

ROOT = Path(__file__).resolve().parent
METHODS = ("greedy", "hill", "anneal", "beam", "delta")


def generate(seed):
    rng = random.Random(seed)
    patterns = []
    seen = set()
    while len(patterns) < 256:
        ones = set(rng.sample(range(64), 32))
        p = "".join("1" if j in ones else "0" for j in range(64))
        if p not in seen:
            seen.add(p)
            patterns.append(p)
    requests = [rng.randrange(256)]
    for _ in range(1023):
        x = rng.randrange(255)
        requests.append(x + (x >= requests[-1]))
    data = "64 192 256 1024\n" + "\n".join(patterns + list(map(str, requests))) + "\n"
    return data, patterns, requests


def verify(output, patterns, requests):
    """Replay every global operation independently of the block solver."""
    it = iter(output.splitlines())
    sheets = [next(it) for _ in range(192)]
    assert all(len(s) == 64 and set(s) <= set("01.") for s in sheets)
    masks = [sum((c != ".") << j for j, c in enumerate(s)) for s in sheets]
    blacks = [sum((c == "1") << j for j, c in enumerate(s)) for s in sheets]
    covers = [[k for k, m in enumerate(masks) if m & (1 << j)] for j in range(64)]
    windows = [[j for j, c in enumerate(s) if c != "."] for s in sheets]
    order = list(range(192))
    target = [sum((c == "1") << j for j, c in enumerate(s)) for s in patterns]
    errors = total = 0
    for a in requests:
        count = int(next(it))
        assert 0 <= count <= 384
        total += count
        for _ in range(count):
            k, d = map(int, next(it).split())
            assert 0 <= k < 192 and 0 <= d < 192
            pos = order.index(k)
            # A sheet must be the first opaque sheet on at least one window.
            assert any(
                all(z == k or order.index(z) > pos for z in covers[j]) for j in windows[k]
            ), (k, d, "hidden sheet")
            order.pop(pos)
            order.insert(d, k)
        covered = value = 0
        for k in order:
            value |= blacks[k] & ~covered
            covered |= masks[k]
        errors += value != target[a]
    assert next(it, None) is None
    return errors, total, 384 * errors + total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--backend", default="all", choices=("all", "none", "scipy", "ortools"))
    parser.add_argument("--steps", type=int, default=8000)
    parser.add_argument("--output", type=Path, default=ROOT / "benchmark.csv")
    parser.add_argument("--log", type=Path, default=ROOT / "benchmark.log")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    logger.remove()
    logger.add(sys.stdout, format="{time:HH:mm:ss} | {level} | {message}")
    logger.add(args.log, rotation="2 MB", format="{time} | {level} | {message}")
    backends = (
        ("none", "scipy", "ortools")
        if args.backend == "all"
        else ("none", args.backend)
        if args.backend != "none"
        else ("none",)
    )
    rows = []
    for seed in range(args.seeds):
        data, patterns, requests = generate(seed)
        for number, method in enumerate(METHODS, 1):
            for backend in backends:
                start = perf_counter()
                suffix = "" if backend == "none" else f"_{backend}"
                script = ROOT / "standalone" / f"{number:02}_{method}{suffix}.py"
                process = subprocess.run(
                    [sys.executable, str(script), "--steps", str(args.steps)],
                    input=data,
                    text=True,
                    capture_output=True,
                    timeout=20,
                    check=True,
                )
                elapsed = perf_counter() - start
                errors, moves, score = verify(process.stdout, patterns, requests)
                row = dict(
                    seed=seed,
                    method=method,
                    backend=backend,
                    errors=errors,
                    moves=moves,
                    score=score,
                    elapsed_sec=round(elapsed, 6),
                )
                rows.append(row)
                logger.info("{}", row)
                assert errors == 0
    with args.output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for method in METHODS:
        for backend in backends:
            selected = [r for r in rows if r["method"] == method and r["backend"] == backend]
            logger.info(
                "{} / {} | mean score {:.1f} | mean time {:.3f}s",
                method,
                backend,
                sum(r["score"] for r in selected) / len(selected),
                sum(r["elapsed_sec"] for r in selected) / len(selected),
            )


if __name__ == "__main__":
    main()
