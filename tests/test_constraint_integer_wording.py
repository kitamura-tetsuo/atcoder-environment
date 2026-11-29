"""Accept explicit integer wording while retaining structured-parser failures."""

from __future__ import annotations

from pathlib import Path

import pytest

from atcoder_env.constraint_parser import analyze_statement
from atcoder_env.structured_constraints import StructuredConstraints

URL = "https://atcoder.jp/contests/abc486/tasks/abc486_d"
FIXTURES = Path(__file__).with_name("fixtures")
FIXTURE = FIXTURES / "abc486_d_constraints.html"


def test_abc486_d_integer_wording_preserves_every_official_bound() -> None:
    result = analyze_statement(FIXTURE.read_bytes(), URL, max_size=12)
    assert result.method == "parsed_structured"
    assert result.unsupported == []
    assert result.recognized == result.constraints
    assert len(result.constraints) == 4
    model = result.spec
    assert isinstance(model, StructuredConstraints)
    assert (model.size_name, model.size_min, model.size_max) == ("N", 1, 6000)
    assert model.stress_max_size == 12
    for case in model.edge_cases():
        header, *rows = model.serialize(case).splitlines()
        assert 1 <= int(header) <= 12
        assert len(rows) == int(header)
        for row in rows:
            values = list(map(int, row.split()))
            assert len(values) == 2
            assert all(1 <= value <= 10**9 for value in values)


@pytest.mark.parametrize("size", [1, 6000])
@pytest.mark.parametrize(("pattern", "endpoint"), [("constant", 1), ("constant_max", 10**9)])
def test_abc486_d_bench_reaches_both_endpoints(size: int, pattern: str, endpoint: int) -> None:
    model = analyze_statement(FIXTURE.read_bytes(), URL).spec
    assert isinstance(model, StructuredConstraints)
    case = model.benchmark_case(size, seed=42, pattern=pattern)
    header, *rows = model.serialize(case).splitlines()
    assert int(header) == size
    assert rows == [f"{endpoint} {endpoint}"] * size
    assert case == model.benchmark_case(size, seed=42, pattern=pattern)


def test_given_numbers_wording_also_applies_to_array_parser() -> None:
    source = (
        (FIXTURES / "abc485_c_constraints.html")
        .read_bytes()
        .replace(b"All input values are integers.", b"All given numbers are integers.")
    )
    result = analyze_statement(source, "https://atcoder.jp/contests/abc485/tasks/abc485_c")
    assert result.spec is not None
    assert result.unsupported == []
    assert result.recognized == result.constraints


def test_structured_unknown_condition_is_preserved_and_blocks_generation() -> None:
    condition = "The sum of all prices is even."
    source = FIXTURE.read_bytes().replace(b"</ul>", f"<li>{condition}</li></ul>".encode())
    result = analyze_statement(source, URL)
    assert result.spec is None
    assert condition in result.constraints
    assert any(reason.startswith("Unsupported input format:") for reason in result.unsupported)
    assert any(
        "Unsupported structured constraints: Unsupported structured bound" in reason
        for reason in result.unsupported
    )


def test_structured_missing_integer_type_reports_actual_failure() -> None:
    source = FIXTURE.read_bytes().replace(b"<li>All given numbers are integers.</li>", b"")
    result = analyze_statement(source, URL)
    assert result.spec is None
    assert any(reason.startswith("Unsupported input format:") for reason in result.unsupported)
    assert any(
        "Not every input variable is explicitly integer" in reason for reason in result.unsupported
    )
