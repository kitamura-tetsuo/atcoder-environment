"""Exercise input starter generation, command routing, and source preservation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from atcoder_env import cli, constraints
from atcoder_env.config import load_config
from atcoder_env.input_template import generate_input_template
from atcoder_env.workspace import create_workspace

URL = "https://atcoder.jp/contests/adt_all_20261203_2/tasks/abc389_e"
# The input and bounds follow ABC389 E, including the ADT task URL variant.
STATEMENT = rb"""<html><body><div id="task-statement"><span class="lang-en">
<section><h3>Constraints</h3><ul>
<li><var>1 \leq N \leq 2 \times 10^5</var></li>
<li><var>1 \leq M \leq 10^{18}</var></li>
<li><var>1 \leq P_i \leq 2 \times 10^9</var></li>
<li>All input values are integers.</li>
</ul></section>
<section><h3>Input</h3><p>The input is given from Standard Input in the following format:</p>
<pre><var>N</var> <var>M</var>
<var>P_1</var> <var>\ldots</var> <var>P_N</var>
</pre></section>
<section><h3>Sample Input 1</h3><pre>3 9
4 1 9
</pre></section>
<section><h3>Sample Output 1</h3><pre>3
</pre></section>
</span></div></body></html>"""


def assert_price_reader(source: str) -> None:
    assert "def solve() -> str:\n    n, m = li()\n    p = li()\n" in source
    assert "raise NotImplementedError" not in source
    assert "sys.stdout.write(solve())" in source


@pytest.mark.parametrize("template", ["array", "tree"])
def test_generation_installs_requested_reader_and_runnable_empty_solution(tmp_path, template):
    root = create_workspace(tmp_path / "problem", url=URL, template=template)
    brute_before = (root / "brute.py").read_bytes()
    result = generate_input_template(load_config(root), html=STATEMENT)
    assert result["status"] == "INSTALLED", result
    source = (root / "main.py").read_text()
    assert_price_reader(source)
    draft = Path(result["draft"])
    assert draft.read_text() == source
    assert (draft.parent / "statement.html").read_bytes() == STATEMENT
    assert json.loads((draft.parent / "report.json").read_text()) == result
    assert (root / "brute.py").read_bytes() == brute_before
    run = subprocess.run(
        [sys.executable, str(root / "main.py")],
        input="3 9\n4 1 9\n",
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == ""


@pytest.mark.parametrize("legacy", ["helpers", "helpers_japanese_crlf", "solve_data"])
def test_generation_upgrades_exact_legacy_starters(tmp_path, legacy):
    root = create_workspace(tmp_path / "problem", url=URL)
    main = root / "main.py"
    source = main.read_text()
    if legacy.startswith("helpers"):
        source = source.replace(
            '    return ""\n',
            '    raise NotImplementedError("Implement main.py for this problem before testing.")\n',
        )
        if legacy == "helpers_japanese_crlf":
            source = source.replace(
                "# Increase the recursion limit for PyPy and CPython.",
                "# 再帰上限の引き上げ（PyPy/CPython 共通でよく使う設定）",
            ).replace("# Fast input.", "# 高速入力")
            source = source.replace("\n", "\r\n")
    else:
        source = (
            "# AI-assisted reusable template source:\n"
            "# https://github.com/kitamura-tetsuo/atcoder-environment\n"
            '"""Implement the solution to the selected problem using its actual input format."""\n'
            "\nimport sys\n\n\n"
            "def solve(data: str) -> str:\n"
            "    # TODO: Parse the problem input and implement the optimized solution.\n"
            '    raise NotImplementedError("Implement main.py for this problem before testing.")\n'
            '\n\nif __name__ == "__main__":\n'
            "    sys.stdout.write(solve(sys.stdin.read()))\n"
        )
    main.write_bytes(source.encode("utf-8"))
    result = generate_input_template(load_config(root), html=STATEMENT)
    assert result["status"] == "INSTALLED", result
    assert_price_reader(main.read_text())


@pytest.mark.parametrize("edit", ["solution", "comment", "invalid_syntax"])
def test_generation_preserves_every_user_edit_and_saves_a_separate_draft(tmp_path, edit):
    root = create_workspace(tmp_path / "problem", url=URL)
    main = root / "main.py"
    if edit == "solution":
        source = "print('my answer')\n"
    elif edit == "comment":
        source = main.read_text() + "\n# My notes for the solution.\n"
    else:
        source = "def solve(:\n"
    main.write_text(source)
    result = generate_input_template(load_config(root), html=STATEMENT)
    assert result["status"] == "PRESERVED", result
    assert main.read_text() == source
    assert_price_reader(Path(result["draft"]).read_text())


def test_generation_does_not_follow_main_symlink(tmp_path):
    root = create_workspace(tmp_path / "problem", url=URL)
    main = root / "main.py"
    other = tmp_path / "personal.py"
    other.write_text(main.read_text())
    before = other.read_bytes()
    main.unlink()
    main.symlink_to(other)
    result = generate_input_template(load_config(root), html=STATEMENT)
    assert result["status"] == "PRESERVED", result
    assert main.is_symlink()
    assert other.read_bytes() == before
    assert_price_reader(Path(result["draft"]).read_text())


def test_generation_can_create_missing_main_and_reimport_without_changing_it(tmp_path):
    root = create_workspace(tmp_path / "problem", url=URL)
    main = root / "main.py"
    main.unlink()
    config = load_config(root)
    installed = generate_input_template(config, html=STATEMENT)
    assert installed["status"] == "INSTALLED", installed
    source = main.read_bytes()
    repeated = generate_input_template(config, html=STATEMENT)
    assert repeated["status"] == "UNCHANGED", repeated
    assert main.read_bytes() == source


def test_unsupported_input_preserves_scaffold_and_reports_reason(tmp_path):
    root = create_workspace(tmp_path / "problem", url=URL)
    main = root / "main.py"
    before = main.read_bytes()
    invalid = STATEMENT.replace(b"<h3>Input</h3>", b"<h3>Unknown Format</h3>")
    result = generate_input_template(load_config(root), html=invalid)
    assert result["status"] == "UNSUPPORTED", result
    assert result["reason"]
    assert "draft" not in result
    assert main.read_bytes() == before


def test_failed_statement_fetch_leaves_original_source_and_saves_diagnostics(tmp_path, monkeypatch):
    root = create_workspace(tmp_path / "problem", url=URL)
    before = (root / "main.py").read_bytes()

    def unavailable(url):
        raise ValueError("Task page unavailable")

    monkeypatch.setattr(constraints, "fetch_statement", unavailable)
    result = generate_input_template(load_config(root))
    assert result["status"] == "ERROR"
    assert "Task page unavailable" in result["error"]
    assert (root / "main.py").read_bytes() == before
    report = next((root / ".ac" / "input").glob("*/report.json"))
    assert json.loads(report.read_text()) == result


@pytest.mark.parametrize("options", [[], ["--no-constraints"], ["--template", "tree"]])
def test_prepare_fetches_once_and_generates_price_reader_for_all_template_paths(
    tmp_path, monkeypatch, options
):
    root = tmp_path / "problem"
    fetched = []

    def fetch(url):
        fetched.append(url)
        return STATEMENT

    monkeypatch.setattr(cli, "download_samples", lambda config: 0)
    monkeypatch.setattr(constraints, "fetch_statement", fetch)
    assert cli.main(["prepare", URL, "-d", str(root), *options]) == 0
    assert fetched == [URL]
    assert_price_reader((root / "main.py").read_text())
    assert (root / "constraints.toml").exists() == (options == [])


def test_offline_constraints_generates_main_without_network_and_preserves_edited_solution(
    tmp_path, monkeypatch
):
    root = create_workspace(tmp_path / "problem", url=URL)
    html = tmp_path / "statement.html"
    html.write_bytes(STATEMENT)
    monkeypatch.setattr(
        constraints,
        "fetch_statement",
        lambda url: pytest.fail("--html must not fetch the task page"),
    )
    assert cli.main(["constraints", str(root), "--html", str(html)]) == 0
    assert_price_reader((root / "main.py").read_text())
    source = "print('my implemented solution')\n"
    (root / "main.py").write_text(source)
    assert cli.main(["constraints", str(root), "--html", str(html)]) == 0
    assert (root / "main.py").read_text() == source
    reports = [
        json.loads(path.read_text())
        for path in (root / ".ac" / "constraints").glob("*/report.json")
    ]
    assert {report["input_code"]["status"] for report in reports} == {"INSTALLED", "PRESERVED"}
    for report in reports:
        assert_price_reader(Path(report["input_code"]["draft"]).read_text())
