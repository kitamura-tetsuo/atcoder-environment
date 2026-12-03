"""Exercise generated readers against complete, varied input formats."""

from __future__ import annotations

import html as html_module
import io
from pathlib import Path
from textwrap import indent

import pytest

from atcoder_env.input_codegen import analyze_input

URL = "https://atcoder.jp/contests/adt_all_20261203_2/tasks/abc389_e"


def statement(
    input_format: str,
    *,
    clauses: tuple[str, ...] = ("All input values are integers.",),
    samples: tuple[str, ...] = (),
    extra_input: str = "",
) -> bytes:
    constraints = "".join(f"<li>{html_module.escape(clause)}</li>" for clause in clauses)
    sample_sections = "".join(
        f"<section><h3>Sample Input {i}</h3><pre>{html_module.escape(sample)}</pre></section>"
        for i, sample in enumerate(samples, 1)
    )
    return (
        '<div id="task-statement"><span class="lang-en">'
        f"<section><h3>Constraints</h3><ul>{constraints}</ul></section>"
        f"<section><h3>Input</h3><pre>{html_module.escape(input_format)}</pre>"
        f"{extra_input}</section>{sample_sections}</span></div>"
    ).encode()


def read_generated(source: bytes, data: str, *, url: str = URL) -> tuple[str, dict]:
    """Execute only a reader generated from the test-owned format and samples."""
    result = analyze_input(source, url)
    assert result.body is not None, result.reason
    assert result.reason is None
    assert result.input_format is not None
    assert "NotImplementedError" not in result.body
    stream = io.StringIO(data + "REMAINDER\n")
    scope = {
        "input": stream.readline,
        "inp": lambda: stream.readline().rstrip("\r\n"),
        "ii": lambda: int(stream.readline()),
        "mi": lambda: map(int, stream.readline().split()),
        "li": lambda: list(map(int, stream.readline().split())),
    }
    code = "def read():\n" + indent(result.body, "    ") + "\n    return locals()\n"
    exec(compile(code, "<generated-input-reader>", "exec"), scope)
    values = scope["read"]()
    assert stream.read() == "REMAINDER\n"
    return result.body, values


def test_square_price_emits_requested_helpers_and_reads_large_budget() -> None:
    source = statement(
        "N M\nP_1 \\ldots P_N\n",
        clauses=(
            r"1 \leq N \leq 2 \times 10^5",
            r"1 \leq M \leq 10^{18}",
            r"1 \leq P_i \leq 2 \times 10^9",
            "All input values are integers.",
        ),
        samples=("3 9\n4 1 9\n",),
    )
    body, values = read_generated(source, "3 1000000000000000000\n4 1 2000000000\n")
    assert body == "n, m = li()\np = li()"
    assert values == {"n": 3, "m": 10**18, "p": [4, 1, 2_000_000_000]}


def test_sleep_log_reads_later_count_and_query_columns() -> None:
    source = statement("N\nA_1 \\ldots A_N\nQ\nl_1 r_1\n\\vdots\nl_Q r_Q\n")
    _, values = read_generated(
        source,
        "5\n0 2 5 7 10\n3\n1 3\n4 8\n0 10\n",
        url="https://atcoder.jp/contests/abc305/tasks/abc305_d",
    )
    assert values["n"] == 5
    assert values["a"] == [0, 2, 5, 7, 10]
    assert values["q"] == 3
    assert values["l"] == [1, 4, 0]
    assert values["r"] == [3, 8, 10]


def test_virus_reads_weighted_edges_followed_by_two_independent_arrays() -> None:
    source = statement(
        "N M\nU_1 V_1 W_1\n\\vdots\nU_M V_M W_M\nK\nA_1 \\ldots A_K\nD\nX_1 \\ldots X_D\n"
    )
    _, values = read_generated(
        source,
        "4 3\n1 2 9\n2 3 1\n3 4 2\n2\n1 4\n3\n2 5 10\n",
        url="https://atcoder.jp/contests/abc307/tasks/abc307_f",
    )
    assert values["u"] == [1, 2, 3]
    assert values["v"] == [2, 3, 4]
    assert values["w"] == [9, 1, 2]
    assert values["a"] == [1, 4]
    assert values["x"] == [2, 5, 10]
    assert (values["n"], values["m"], values["k"], values["d"]) == (4, 3, 2, 3)


@pytest.mark.parametrize(
    ("input_format", "data", "expected"),
    [
        ("A\nB\n", "17\n-9\n", {"a": 17, "b": -9}),
        (
            "N\nA_0 \\ldots A_{N-1}\nB_0 \\ldots B_{N-1}\n",
            "3\n-1 0 1\n8 9 10\n",
            {"n": 3, "a": [-1, 0, 1], "b": [8, 9, 10]},
        ),
        (
            "N\nA_1\n\\vdots\nA_N\n",
            "3\n2\n7\n-1\n",
            {"n": 3, "a": [2, 7, -1]},
        ),
        ("N\nA_1 \\ldots A_N\n", "0\n\n", {"n": 0, "a": []}),
    ],
)
def test_scalar_and_array_readers_preserve_input_order(input_format, data, expected) -> None:
    _, values = read_generated(statement(input_format), data)
    for name, value in expected.items():
        assert values[name] == value


@pytest.mark.parametrize("n", [1, 4])
def test_n_minus_one_repeated_rows_handle_empty_tree(n: int) -> None:
    source = statement("N\nU_1 V_1\n\\vdots\nU_{N-1} V_{N-1}\n")
    data = f"{n}\n" + "".join(f"{i} {i + 1}\n" for i in range(1, n))
    _, values = read_generated(source, data)
    assert values["u"] == list(range(1, n))
    assert values["v"] == list(range(2, n + 1))


def test_matrix_is_stored_as_rows_with_declared_height_and_width() -> None:
    source = statement("H W\nA_{1,1} \\ldots A_{1,W}\n\\vdots\nA_{H,1} \\ldots A_{H,W}\n")
    _, values = read_generated(source, "2 3\n1 2 3\n4 5 6\n")
    assert (values["h"], values["w"]) == (2, 3)
    assert values["a"] == [[1, 2, 3], [4, 5, 6]]


@pytest.mark.parametrize(
    "string_clause",
    [
        "S_i is a string of length W consisting of digits.",
        r"S_i (1 \le i \le H) is a string of length W consisting of digits.",
    ],
)
def test_string_grid_uses_whole_lines_and_preserves_digits(string_clause: str) -> None:
    source = statement(
        "H W\nS_1\n\\vdots\nS_H\n",
        clauses=(
            "H and W are integers.",
            r"1 \leq H,W \leq 10",
            string_clause,
        ),
        samples=("2 3\n001\n010\n",),
    )
    _, values = read_generated(source, "2 3\n007\n000\n")
    assert values["s"] == ["007", "000"]
    assert (values["h"], values["w"]) == (2, 3)


@pytest.mark.parametrize(
    "clause", ["N is a three-digit integer.", "N is a positive 3-digit integer."]
)
def test_integer_digit_count_description_does_not_make_a_string(clause: str) -> None:
    source = statement("N\n", clauses=(clause,), samples=("123\n",))
    _, values = read_generated(source, "456\n")
    assert values["n"] == 456


def test_scalar_string_type_overrides_numeric_looking_samples() -> None:
    source = statement(
        "S\n",
        clauses=("S is a string consisting of digits.",),
        samples=("00123\n", "99\n"),
    )
    body, values = read_generated(source, "00042\r\n")
    assert "inp()" in body
    assert values["s"] == "00042"


def test_mixed_scalar_line_converts_only_the_integer_field() -> None:
    source = statement(
        "S K\n",
        clauses=("S is a string consisting of digits.", "K is an integer."),
        samples=("00123 2\n",),
    )
    _, values = read_generated(source, "007 19\n")
    assert values["s"] == "007"
    assert values["k"] == 19


def test_horizontal_string_array_preserves_tokens() -> None:
    source = statement(
        "N\nS_1 \\ldots S_N\n",
        clauses=(
            "N is an integer.",
            "S_i is a string consisting of lowercase English letters.",
        ),
        samples=("3\napple pear fig\n",),
    )
    _, values = read_generated(source, "3\nfox cat owl\n")
    assert values["s"] == ["fox", "cat", "owl"]


def test_two_strings_on_one_line_remain_strings() -> None:
    source = statement(
        "S T\n",
        clauses=("S and T are strings consisting of digits.",),
        samples=("001 002\n",),
    )
    _, values = read_generated(source, "007 000\n")
    assert values["s"] == "007"
    assert values["t"] == "000"


def test_unrelated_constraint_limitations_do_not_block_input_code() -> None:
    source = statement(
        "N\nA_1 \\ldots A_N\n",
        clauses=("All input values are integers.", "The sum of A is a prime number."),
    )
    _, values = read_generated(source, "3\n2 3 2\n")
    assert values["a"] == [2, 3, 2]


def test_english_input_selected_even_when_japanese_subtree_comes_first() -> None:
    japanese = b'<span class="lang-ja"><section><h3>Input</h3><pre>X Y Z\n</pre></section></span>'
    source = japanese + statement("N M\nP_1 \\ldots P_N\n")
    body, values = read_generated(source, "2 10\n3 4\n")
    assert body == "n, m = li()\np = li()"
    assert values["p"] == [3, 4]


def test_lowercase_collisions_keep_distinct_counts_and_array_values() -> None:
    source = statement("N n\nA_1 \\ldots A_N\nB_1 \\ldots B_n\n")
    _, values = read_generated(source, "2 3\n4 5\n6 7 8\n")
    assert values["a"] == [4, 5]
    assert values["b"] == [6, 7, 8]
    assert {2, 3} <= {value for value in values.values() if isinstance(value, int)}


@pytest.mark.parametrize("name", ["li", "input", "int", "range", "class"])
def test_helper_and_keyword_names_do_not_break_later_reads(name: str) -> None:
    source = statement(f"{name}\nN\nA_1 \\ldots A_N\n")
    _, values = read_generated(source, "77\n2\n4 9\n")
    assert values["a"] == [4, 9]
    assert 77 in values.values()


@pytest.mark.parametrize(
    "source",
    [
        b"<html><title>Sign in</title></html>",
        statement("X\n").replace(b"lang-en", b"lang-ja"),
        statement("N\n") + statement("N\n"),
        statement("N\n").replace(b"<h3>Input</h3>", b"<h3>Output</h3>"),
        statement("N\n").replace(
            b"</span>", b"<section><h3>Input</h3><pre>X</pre></section></span>"
        ),
        statement("S\n", clauses=()),
        statement("N\nA_1 \\ldots A_{N+unknown}\n"),
        statement("N\nK_1 A_{1,1} \\ldots A_{1,K_1}\n\\vdots\nK_N A_{N,1} \\ldots A_{N,K_N}\n"),
    ],
)
def test_unsupported_input_never_emits_a_partial_reader(source: bytes) -> None:
    result = analyze_input(source, URL)
    assert result.body is None
    assert result.reason


def test_query_variants_are_not_mistaken_for_one_scalar_per_query() -> None:
    source = statement(
        "Q\n\\mathrm{query}_1\n\\vdots\n\\mathrm{query}_Q\n",
        extra_input="<p>Each query has one of these formats.</p><pre>1 x</pre><pre>2</pre>",
    )
    result = analyze_input(source, URL)
    assert result.body is None
    assert result.reason


def test_statement_tokens_cannot_execute_during_code_generation(tmp_path: Path) -> None:
    marker = tmp_path / "executed"
    payload = f"N\nA_1 \\ldots A_{{__import__('pathlib').Path({str(marker)!r}).touch()}}\n"
    result = analyze_input(statement(payload), URL)
    assert result.body is None
    assert result.reason
    assert not marker.exists()
