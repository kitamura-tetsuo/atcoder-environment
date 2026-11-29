"""Compare standalone solutions on identical inputs; independently verify and score."""

import argparse
import csv
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

from loguru import logger

ROOT = Path(__file__).resolve().parent
METHODS = ("greedy", "hill", "anneal", "beam", "delta")
BACKENDS = ("none", "scipy", "ortools")


def generate(seed):
    rng = random.Random(seed)
    n, m, k = 128, 150, 3
    points = [divmod(v, n) for v in rng.sample(range(n * n), m + 1)]
    limit = sum(abs(a - c) + abs(b - d) for (a, b), (c, d) in zip(points, points[1:], strict=False))
    return "\n".join([f"{n} {m} {k} {limit}"] + [f"{a} {b}" for a, b in points]) + "\n"


def verify(data, output):
    lines = data.splitlines()
    n, m, k, limit = map(int, lines[0].split())
    points = [tuple(map(int, line.split())) for line in lines[1:]]
    p, goals = points[0], points[1:]
    lines = output.splitlines()
    if len(lines) < k:
        raise ValueError("Missing initial circles")

    def inside(p):
        return len(p) == 2 and all(0 <= v < n for v in p)

    circles = Counter()
    for line in lines[:k]:
        c = tuple(map(int, line.split()))
        if not inside(c):
            raise ValueError("Invalid initial circle")
        circles[c] += 1
    ops = lines[k:]
    if len(ops) > limit:
        raise ValueError("Too many operations")
    moves = {"U": (-1, 0), "D": (1, 0), "L": (0, -1), "R": (0, 1)}
    v = jumps = 0
    for op in ops:
        fields = op.split()
        if len(fields) == 1 and fields[0] in moves:
            di, dj = moves[fields[0]]
            p = p[0] + di, p[1] + dj
        elif len(fields) == 3 and fields[0] == "J":
            c = tuple(map(int, fields[1:]))
            if not inside(c) or circles[c] <= 0:
                raise ValueError(f"No circle at {c}")
            circles[c] -= 1
            circles[p] += 1
            p = 2 * c[0] - p[0], 2 * c[1] - p[1]
            jumps += 1
        else:
            raise ValueError(f"Invalid operation: {op}")
        if not inside(p):
            raise ValueError("Out of bounds")
        if v < m and p == goals[v]:
            v += 1
    score = m + limit - len(ops) + 1 if v == m else v + 1
    return v, len(ops), jumps, score


def official_score(vis, data, output):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inp, out = tmp / "input.txt", tmp / "output.txt"
        inp.write_text(data)
        out.write_text(output)
        run = subprocess.run(
            [str(vis), str(inp), str(out), "--no-vis"],
            cwd=tmp,
            text=True,
            capture_output=True,
            check=True,
            timeout=10,
        )
        match = re.search(r"Score\s*=\s*(\d+)", run.stdout + "\n" + run.stderr)
        if not match:
            raise ValueError(f"No official score: {run.stdout} {run.stderr}")
        return int(match[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--backend", choices=("all", *BACKENDS), default="all")
    parser.add_argument("--input-dir", type=Path, help="Official tools/in directory")
    parser.add_argument("--vis", type=Path, help="Compiled official vis binary")
    parser.add_argument("--output", type=Path, default=ROOT / "benchmark.csv")
    parser.add_argument("--log", type=Path, default=ROOT / "benchmark.log")
    parser.add_argument("--steps", type=int)
    parser.add_argument("--width", type=int)
    parser.add_argument("--seconds", type=float)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    logger.remove()
    logger.add(sys.stdout)
    logger.add(args.log)
    backends = (
        BACKENDS
        if args.backend == "all"
        else (("none", args.backend) if args.backend != "none" else ("none",))
    )
    inputs = sorted(args.input_dir.glob("*.txt")) if args.input_dir else None
    if inputs is not None and len(inputs) < args.seeds:
        parser.error("Not enough input files")
    rows = []
    for seed in range(args.seeds):
        data = inputs[seed].read_text() if inputs is not None else generate(seed)
        case = inputs[seed].stem if inputs is not None else str(seed)
        for i, method in enumerate(METHODS, 1):
            for backend in backends:
                suffix = "" if backend == "none" else f"_{backend}"
                script = ROOT / "standalone" / f"{i:02}_{method}{suffix}.py"
                cmd = [sys.executable, str(script)]
                for key in ("steps", "width", "seconds"):
                    value = getattr(args, key)
                    if value is not None:
                        cmd += [f"--{key}", str(value)]
                start = perf_counter()
                run = subprocess.run(
                    cmd, input=data, text=True, capture_output=True, check=True, timeout=10
                )
                elapsed = perf_counter() - start
                visited, ops, jumps, score = verify(data, run.stdout)
                m = int(data.split()[1])
                if visited != m:
                    raise ValueError(f"{script.name}: visited {visited}/{m}")
                judge_score = (
                    official_score(args.vis.resolve(), data, run.stdout) if args.vis else ""
                )
                if args.vis and judge_score != score:
                    raise ValueError(f"Score mismatch: {judge_score} != {score}")
                row = dict(
                    case=case,
                    method=method,
                    backend=backend,
                    visited=visited,
                    operations=ops,
                    jumps=jumps,
                    score=score,
                    official_score=judge_score,
                    elapsed_sec=round(elapsed, 6),
                )
                rows.append(row)
                logger.info("{}", row)
                if elapsed > 2:
                    logger.warning("Local wall time exceeds the 2-second contest limit")
    with args.output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for method in METHODS:
        for backend in backends:
            group = [r for r in rows if r["method"] == method and r["backend"] == backend]
            logger.info(
                "{} {}: mean score={:.1f}, mean elapsed={:.3f}s, max elapsed={:.3f}s",
                method,
                backend,
                sum(r["score"] for r in group) / len(group),
                sum(r["elapsed_sec"] for r in group) / len(group),
                max(r["elapsed_sec"] for r in group),
            )


if __name__ == "__main__":
    main()
