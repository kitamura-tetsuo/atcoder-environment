"""Regenerate single-file submissions after editing solver.py."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    source = (ROOT / "solver.py").read_text()
    for i, method in enumerate(("greedy", "hill", "anneal", "beam", "delta"), 1):
        for backend in ("none", "scipy", "ortools"):
            suffix = "" if backend == "none" else f"_{backend}"
            name = f"{i:02}_{method}{suffix}.py"
            content = source.replace('METHOD = "greedy"', f'METHOD = "{method}"').replace(
                'BACKEND = "none"', f'BACKEND = "{backend}"'
            )
            (ROOT / "standalone" / name).write_text(content)


if __name__ == "__main__":
    main()
