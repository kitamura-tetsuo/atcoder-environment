"""Check that manual edit guides are specific, complete, and conservative."""

from __future__ import annotations

import ast

import pytest

from atcoder_env.case_guidance import (
    GUIDANCE_END,
    GUIDANCE_START,
    parameter_guidance,
    render_guidance,
    render_manual_cases,
)
from atcoder_env.constraint_parser import ConstraintAnalysis
from atcoder_env.structured_constraints import StructuredConstraints

URL = "https://atcoder.jp/contests/abc486/tasks/abc486_d"
INPUT = (
    "<var>N</var>\n<var>L_1</var> <var>P_1</var>\n"
    "<var>\\vdots</var>\n<var>L_N</var> <var>P_N</var>\n"
)
CLAUSES = [
    r"1 \leq N \leq 6000",
    r"1 \leq L_i \leq 10^9",
    r"1 \leq P_i \leq 10^9",
    "All given numbers are integers.",
]


def analysis(clauses=None, *, input_format=INPUT, spec=None):
    return ConstraintAnalysis(
        spec,
        input_format,
        CLAUSES if clauses is None else clauses,
        [],
        [] if spec else ["Unsupported extra relationship"],
    )


def test_parameters_keep_input_names_dimensions_and_exact_constraint_links():
    parameters = {p["name"]: p for p in parameter_guidance(analysis())}
    assert set(parameters) == {"N", "L", "P"}
    assert parameters["N"]["kind"] == "scalar"
    assert parameters["N"]["dimensions"] == []
    assert (parameters["N"]["min"], parameters["N"]["max"]) == (1, 6000)
    for name, label in (("L", "C2"), ("P", "C3")):
        field = parameters[name]
        assert field["display_name"] == name + "_i"
        assert field["dimensions"] == ["N"]
        assert field["constraints"] == [CLAUSES[int(label[1:]) - 1]]
        assert field["constraint_ids"] == [label]
        assert (field["min"], field["max"]) == (1, 10**9)


def test_manual_scaffold_connects_editable_bounds_and_leaves_hooks_unfinished():
    source = render_manual_cases(analysis(), URL, 12)
    namespace = {}
    exec(compile(source, "cases.py", "exec"), namespace)
    assert namespace["CASES_CONFIGURED"] is False
    assert namespace["STRESS_MAX_SIZE"] == 12
    assert namespace["integer_bounds"]("L") == (1, 10**9)
    namespace["PARAMETERS"]["L"]["max"] = 7
    assert namespace["integer_bounds"]("L") == (1, 7)
    assert namespace["integer_strategy"]("L") is not None
    for hook, args in (
        ("strategy", ()),
        ("serialize", ({},)),
        ("edge_cases", ()),
        ("benchmark_case", (3, 2)),
    ):
        with pytest.raises(NotImplementedError, match="Implement"):
            namespace[hook](*args)
    namespace["PARAMETERS"]["L"]["max"] = None
    with pytest.raises(ValueError, match="Configure PARAMETERS"):
        namespace["integer_bounds"]("L")
    assert CLAUSES[3] in source
    assert "Unsupported extra relationship" in source
    assert source.startswith(GUIDANCE_START)
    assert source.count(GUIDANCE_START) == source.count(GUIDANCE_END) == 1


@pytest.mark.parametrize(
    "clause",
    [
        r"1 \leq L_i \leq N",
        r"1 \leq L_i \leq 10^10000",
        r"1 \leq L_i \leq 10 (i = 1)",
        r"L_i is a string of lowercase English letters.",
        r"1 \leq L_i \leq __import__('os').system('touch injected')",
    ],
)
def test_unknown_or_conditional_bounds_are_never_guessed(clause):
    parameters = {p["name"]: p for p in parameter_guidance(analysis([clause]))}
    assert parameters["L"]["max"] is None
    if clause == r"1 \leq L_i \leq N":
        assert parameters["L"]["min"] == 1
    else:
        assert parameters["L"]["min"] is None


def test_unknown_conditions_remain_visible_even_without_a_variable_match():
    clauses = CLAUSES + ["The sum of all prices is even.", r"L_i < P_i"]
    source = render_manual_cases(analysis(clauses), URL, 30)
    assert "#   [C5] The sum of all prices is even." in source
    assert "#   [C6] L_i < P_i" in source
    parameters = {p["name"]: p for p in parameter_guidance(analysis(clauses))}
    assert "C6" in parameters["L"]["constraint_ids"]
    assert "C6" in parameters["P"]["constraint_ids"]
    assert "C6" not in parameters["N"]["constraint_ids"]


def test_unparsed_input_falls_back_to_var_tags_without_latex_or_index_names():
    malformed = (
        "<var>N</var>\n<var>L_1</var> <var>P_1</var>\n"
        "<var>\\vdots</var>\n<var>L_N</var> <var>P_N</var> broken"
    )
    parameters = parameter_guidance(analysis(input_format=malformed))
    assert [p["name"] for p in parameters] == ["N", "L", "P"]
    assert all(p["name"] not in {"vdots", "i", "leq"} for p in parameters)


def test_missing_statement_data_has_explicit_manual_todos():
    source = render_manual_cases(analysis([], input_format=None), URL, 30)
    ast.parse(source)
    assert "Copy the Input section" in source
    assert "List every input parameter" in source
    assert "Copy every condition" in source


def test_statement_text_cannot_escape_the_comment_only_guide():
    unsafe = "Unknown condition.\nraise RuntimeError('must remain a comment')"
    source = render_guidance(analysis(CLAUSES + [unsafe]), URL + "\nraise ValueError()", 30)
    assert not ast.parse(source).body
    assert unsafe.splitlines()[1] in source


def test_supported_structured_guide_points_to_authoritative_fields():
    spec = StructuredConstraints(
        "N",
        1,
        6000,
        [
            {"op": "line", "fields": [{"name": "N", "lo": 1, "hi": 6000, "count": True}]},
            {
                "op": "rows",
                "n": "N",
                "variants": [
                    [{"name": "L", "lo": 1, "hi": 10**9}, {"name": "P", "lo": 1, "hi": 10**9}]
                ],
            },
        ],
        12,
        URL,
    )
    source = render_guidance(analysis(spec=spec), URL, 12, supported=True)
    assert "L_i" in source and "P_i" in source
    assert "constraints.toml [size].min / .max" in source
    assert "[structured].steps JSON $[1].variants[0][0].lo / .hi" in source
    assert "[structured].steps JSON $[1].variants[0][1].lo / .hi" in source
    assert "[testing].max_size = 12" in source
    assert "size controls N" in source
    assert not ast.parse(source).body


def test_custom_guide_refers_to_existing_hooks_without_nonexistent_settings():
    source = render_guidance(analysis(), URL, 17, custom=True)
    assert not ast.parse(source).body
    for name in ("PARAMETERS[", "STRESS_MAX_SIZE", "CASES_CONFIGURED"):
        assert name not in source
    assert "Existing generator code is preserved" in source
    assert "not active configuration" in source
    assert "import stress cap was 17" in source
    for name in ("strategy()", "serialize()", "edge_cases()", "benchmark_case()"):
        assert name in source
    for clause in CLAUSES:
        assert clause in source


def test_var_tag_fallback_does_not_extract_words_from_latex_command_arguments(monkeypatch):
    from atcoder_env import case_guidance

    def unsupported(_):
        raise ValueError("Input is not supported by the AST parser")

    monkeypatch.setattr(case_guidance.oj_parser, "run", unsupported)
    input_format = (
        "<var>N</var> <var>L_1</var> <var>P_1</var>\n"
        "<var>\\text{some prose words here}</var>\n"
        "<var>\\ldots</var><var>\\leq</var><var>\\mathrm{hidden}</var>\n"
    )
    parameters = parameter_guidance(analysis(input_format=input_format))
    assert [parameter["name"] for parameter in parameters] == ["N", "L", "P"]


def test_graph_guide_maps_dependent_fields_to_editable_count_bounds():
    from atcoder_env.graph_constraints import GraphConstraints

    spec = GraphConstraints("N", 2, 100, "M", 1, 200, "U", "V", "C")
    input_format = (
        "<var>N</var> <var>M</var>\n<var>U_1</var> <var>V_1</var> <var>C_1</var>\n"
        "<var>\\vdots</var>\n<var>U_M</var> <var>V_M</var> <var>C_M</var>\n"
    )
    clauses = [
        r"2 \leq N \leq 100",
        r"1 \leq M \leq 200",
        r"1 \leq U_i, V_i \leq N",
        r"1 \leq C_i \leq M",
        r"U_i \neq V_i",
        "All input values are integers.",
    ]
    source = render_guidance(
        analysis(clauses, input_format=input_format, spec=spec), URL, 30, supported=True
    )
    endpoints = (
        "Edit: constraints.toml [vertices].min / .max; "
        "endpoint bounds are fixed to 1..N by the graph model"
    )
    labels = (
        "Edit: constraints.toml [edges].min / .max; "
        "label bounds are fixed to 1..M by the graph model"
    )
    assert source.count(endpoints) == 2
    assert source.count(labels) == 1
    for fixed_key in ("endpoint_min", "endpoint_max", "label_min", "label_max"):
        assert fixed_key not in source


@pytest.mark.parametrize("custom", [False, True])
def test_unsupported_guide_explains_retained_benchmark_size_settings(custom):
    source = render_guidance(analysis(), URL, 30, custom=custom)
    assert (
        "If constraints.toml already exists, ac bench still uses it for automatic sizes." in source
    )
    assert "Review/update its size settings or specify --sizes explicitly." in source
