"""Preserve a solver's exit status when an official tester ignores that status."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    status_path = Path(sys.argv[1])
    command = sys.argv[2:]
    error = None
    try:
        result = subprocess.run(command, check=False)
        returncode = result.returncode
    except OSError as exception:
        returncode = 127
        error = f"{type(exception).__name__}: {exception}"
    temporary = status_path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"returncode": returncode, "error": error}) + "\n", encoding="utf-8"
    )
    temporary.replace(status_path)
    return returncode if returncode >= 0 else 128 - returncode


if __name__ == "__main__":
    raise SystemExit(main())
