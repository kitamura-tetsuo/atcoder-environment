"""Exercise readable constraint guidance through actual import and harness entry points."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from atcoder_env import cli
from atcoder_env.harness import case_module
from atcoder_env.workspace import create_workspace

URL = "https://atcoder.jp/contests/abc485/tasks/abc485_c"
FIXTURE = Path(__file__).with_name("fixtures") / "abc485_c_constraints.html"
UNKNOWN_CLAUSE = "The sum of the colors is even."


def unsupported_statement(tmp_path: Path) -> Path:
    source = tmp_path / "unsupported.html"
    source.write_text(
        FIXTURE.read_text().replace("</ul>", f"<li>{UNKNOWN_CLAUSE}</li></ul>"),
        encoding="utf-8",
    )
    return source


def executable_tree(source: str) -> str:
    return ast.dump(ast.parse(source), include_attributes=False)


@pytest.mark.parametrize("template", ["array", "tree"])
@pytest.mark.parametrize("action", ["stress", "bench"])
def test_manual_scaffold_blocks_execution_after_only_bounds_are_edited(
    tmp_path: Path, template: str, action: str
) -> None:
    root = create_workspace(tmp_path / "problem", url=URL, template=template)
    source = unsupported_statement(tmp_path)
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    filename = root / "cases.py"
    scaffold = filename.read_text()
    assert "PARAMETERS" in scaffold
    assert "STRESS_MAX_SIZE" in scaffold
    assert UNKNOWN_CLAUSE in scaffold

    # Editing numeric configuration must not declare unfinished hooks ready.
    tree = ast.parse(scaffold)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "STRESS_MAX_SIZE"
            for target in node.targets
        ):
            node.value = ast.Constant(3)
    scaffold = ast.unparse(tree)
    scaffold += f"\nfrom pathlib import Path\nPath({str(root / 'generator_imported')!r}).touch()\n"
    filename.write_text(scaffold, encoding="utf-8")
    for program in ("main.py", "brute.py"):
        (root / program).write_text(
            "from pathlib import Path\n"
            f"Path({str(root / 'solution_executed')!r}).touch()\nprint(0)\n",
            encoding="utf-8",
        )
    options = ["--sizes", "3", "--repeat", "1"] if action == "bench" else ["--max-examples", "1"]
    assert cli.main([action, str(root), *options]) == 2
    assert not (root / "generator_imported").exists()
    assert not (root / "solution_executed").exists()
    assert not (root / ".ac" / "runs").exists()


def test_custom_generator_survives_unsupported_reimport_and_guide_is_idempotent(
    tmp_path: Path,
) -> None:
    root = create_workspace(tmp_path / "problem", url=URL)
    source = unsupported_statement(tmp_path)
    custom = (
        '"""A user-maintained generator with deliberate formatting."""\n'
        "from __future__ import annotations\n"
        "from hypothesis import strategies as st\n"
        "\n"
        "# Keep the user's custom family and exact serializer.\n"
        "def strategy():\n"
        "    return st.just([1, 1, 2])\n"
        "\n"
        "def serialize(case):\n"
        "    return f\"{len(case)}\\n{' '.join(map(str, case))}\\n\"\n"
        "\n"
        "def benchmark_case(size, seed):\n"
        "    return [1, 2] * size\n"
    )
    filename = root / "cases.py"
    filename.write_text(custom, encoding="utf-8")
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    first = filename.read_text()
    assert UNKNOWN_CLAUSE in first
    assert custom in first
    assert executable_tree(first) == executable_tree(custom)
    with case_module(root) as module:
        assert module.serialize([1, 1, 2]) == "3\n1 1 2\n"
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    assert filename.read_text() == first


def test_unsupported_reimport_replaces_stale_generated_bindings_with_incomplete_scaffold(
    tmp_path: Path,
) -> None:
    root = create_workspace(tmp_path / "problem", url=URL)
    assert cli.main(["constraints", str(root), "--html", str(FIXTURE)]) == 0
    old_toml = (root / "constraints.toml").read_bytes()
    source = unsupported_statement(tmp_path)
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    assert UNKNOWN_CLAUSE in (root / "cases.py").read_text()
    with pytest.raises(ValueError):
        with case_module(root):
            pytest.fail("Stale generated bindings must not bypass an unresolved official condition")
    assert (root / "constraints.toml").read_bytes() == old_toml


def test_supported_guidance_keeps_toml_as_authoritative_configuration(tmp_path: Path) -> None:
    root = create_workspace(tmp_path / "problem", url=URL)
    assert cli.main(["constraints", str(root), "--html", str(FIXTURE), "--max-size", "7"]) == 0
    generated = (root / "cases.py").read_text()
    assert "C_i" in generated
    assert "constraints.toml" in generated
    assert "All input values are integers." in generated
    assert "3 \\times 10^5" in generated
    configuration = root / "constraints.toml"
    configuration.write_text(configuration.read_text().replace("max_size = 7", "max_size = 4"))
    with case_module(root) as module:
        assert max(map(len, module.edge_cases())) == 4
        assert module.serialize([1, 2]) == "2\n1 2\n"

    reports = list((root / ".ac" / "constraints").glob("*/report.json"))
    assert len(reports) == 1
    assert json.loads(reports[0].read_text())["status"] == "INSTALLED"


def test_guidance_markers_inside_custom_strings_are_not_removed(tmp_path: Path) -> None:
    from atcoder_env.case_guidance import GUIDANCE_END, GUIDANCE_START

    root = create_workspace(tmp_path / "problem", url=URL)
    source = unsupported_statement(tmp_path)
    custom = (
        '"""Keep this documentation example intact.\n'
        + GUIDANCE_START
        + "\n# User-owned text inside a string.\n"
        + GUIDANCE_END
        + '\n"""\n'
        + 'def strategy(): return None\ndef serialize(case): return ""\n'
    )
    filename = root / "cases.py"
    filename.write_text(custom)
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    first = filename.read_text()
    assert first.endswith(custom)
    assert executable_tree(first) == executable_tree(custom)
    assert cli.main(["constraints", str(root), "--html", str(source)]) == 2
    assert filename.read_text() == first
