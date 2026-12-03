"""Install input readers only into untouched solution scaffolds."""

from __future__ import annotations

import hashlib
from importlib import resources
from pathlib import Path
from textwrap import indent
from uuid import uuid4

from loguru import logger

from atcoder_env.artifacts import write_json
from atcoder_env.config import Config
from atcoder_env.external import task_parts
from atcoder_env.input_codegen import analyze_input

_SCAFFOLD_BODY = (
    '    # TODO: Parse the problem input and implement the optimized solution.\n    return ""\n'
)
_LEGACY_RAISE = (
    '    raise NotImplementedError("Implement main.py for this problem before testing.")\n'
)


def _template() -> str:
    return (
        resources.files("atcoder_env")
        .joinpath("templates", "array", "main.py.tpl")
        .read_text(encoding="utf-8")
    )


def is_pristine_main(source: str) -> bool:
    """Recognize exact bundled starters, including the two previous versions."""
    current = _template()
    with_helpers = current.replace('    return ""\n', _LEGACY_RAISE)
    previous_helpers = with_helpers.replace(
        "# Increase the recursion limit for PyPy and CPython.",
        "# 再帰上限の引き上げ（PyPy/CPython 共通でよく使う設定）",
    ).replace("# Fast input.", "# 高速入力")
    original = current.partition("import sys\n")[0] + (
        "import sys\n\n\n"
        "def solve(data: str) -> str:\n"
        "    # TODO: Parse the problem input and implement the optimized solution.\n"
        + _LEGACY_RAISE
        + '\n\nif __name__ == "__main__":\n'
        "    sys.stdout.write(solve(sys.stdin.read()))\n"
    )
    return source.replace("\r\n", "\n") in {current, with_helpers, previous_helpers, original}


def render_main(body: str) -> str:
    """Combine a parsed input reader with the standard standalone helpers."""
    template = _template()
    if template.count(_SCAFFOLD_BODY) != 1:
        raise ValueError("The bundled main.py template has an unexpected solve() body")
    source = template.replace(
        _SCAFFOLD_BODY,
        indent(body.rstrip() + "\n", "    ")
        + "\n    # TODO: Implement the optimized solution and return the output.\n"
        '    return ""\n',
    )
    compile(source, "main.py", "exec")
    return source


def generate_input_template(
    config: Config,
    *,
    url: str | None = None,
    html: bytes | None = None,
    folder: Path | None = None,
) -> dict:
    """Generate a reviewable draft, replacing only a known unchanged starter.

    Input generation is independent of constraint coverage. Failure to parse or
    fetch a statement keeps the existing source and is recorded in its report.
    """
    url = url or config.url
    if not url:
        raise ValueError("Set [problem].url in atcoder.toml or provide --url")
    contest, task = task_parts(url)
    url = f"https://atcoder.jp/contests/{contest}/tasks/{task}"
    folder = folder or config.root / ".ac" / "input" / uuid4().hex
    folder.mkdir(parents=True, exist_ok=True)
    report: dict = {"url": url, "status": "ERROR"}
    try:
        if html is None:
            # Reuse the authenticated, bounded fetch used for constraints.
            from atcoder_env.constraints import fetch_statement

            html = fetch_statement(url)
        (folder / "statement.html").write_bytes(html)
        report["statement_sha256"] = hashlib.sha256(html).hexdigest()
        analysis = analyze_input(html, url)
        report["input_format"] = analysis.input_format
        if analysis.body is None:
            report.update(status="UNSUPPORTED", reason=analysis.reason)
            logger.warning("Input reader was not generated: {}", analysis.reason)
            return report
        source = render_main(analysis.body)
        draft = folder / "main.py"
        draft.write_text(source, encoding="utf-8")
        report["draft"] = str(draft)
        report["source_sha256"] = hashlib.sha256(source.encode("utf-8")).hexdigest()
        target = config.root / "main.py"
        if target.is_symlink():
            report.update(status="PRESERVED", reason="main.py is a symbolic link")
        elif not target.exists():
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(source)
            report["status"] = "INSTALLED"
        else:
            current = target.read_text(encoding="utf-8")
            if current == source:
                report["status"] = "UNCHANGED"
            elif is_pristine_main(current):
                target.write_text(source, encoding="utf-8")
                report["status"] = "INSTALLED"
            else:
                report.update(status="PRESERVED", reason="main.py contains user edits")
        if report["status"] == "INSTALLED":
            logger.info("Generated input reader in {}", target)
        elif report["status"] == "UNCHANGED":
            logger.info("Input reader already matches {}", target)
        else:
            logger.info("Preserved existing main.py; generated input draft: {}", draft)
        return report
    except (OSError, ValueError, SyntaxError) as error:
        report["error"] = str(error)
        logger.warning("Input reader generation failed: {}", error)
        return report
    finally:
        write_json(folder / "report.json", report)
