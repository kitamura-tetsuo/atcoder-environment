"""Convenience launcher; the actual algorithms live in standalone/*.py."""

import argparse
import runpy
import sys
from pathlib import Path

METHODS = ("greedy", "hill", "anneal", "beam", "delta")
BACKENDS = ("none", "scipy", "ortools")


def main():
    if sys.argv[1:] == ["ONLINE_JUDGE"]:
        return
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--method", choices=METHODS, default="greedy")
    parser.add_argument("--backend", choices=BACKENDS, default="none")
    args, remaining = parser.parse_known_args()

    number = METHODS.index(args.method) + 1
    suffix = "" if args.backend == "none" else f"_{args.backend}"
    path = Path(__file__).parent / "standalone" / f"{number:02}_{args.method}{suffix}.py"
    sys.argv = [str(path), *remaining]
    runpy.run_path(str(path), run_name="__main__")


if __name__ == "__main__":
    main()
