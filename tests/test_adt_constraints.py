"""Regression tests for constraints encountered in ADT practice contests."""

import pytest
from bs4 import BeautifulSoup
from hypothesis import given, settings

from atcoder_env.constraint_parser import analyze_statement
from atcoder_env.reviewed_constraints import catalog, statement_digest

ADT = "adt_all_20261203_2"

# Minimal statement fixtures: the official input shape and equivalent constraints,
# without sample cases or problem descriptions.
STATEMENTS = {
    "abc305_d": (
        r"N"
        "\n"
        r"A_1 A_2 \ldots A_N"
        "\n"
        r"Q"
        "\n"
        r"l_1 r_1"
        "\n"
        r"l_2 r_2"
        "\n"
        r"\vdots"
        "\n"
        r"l_Q r_Q",
        [
            r"3 \leq N \lt 2 \times 10^5",
            "N is odd.",
            r"0=A_1 \lt A_2 \lt \cdots \lt A_N \leq 10^9",
            r"1 \leq Q \leq 2 \times 10^5",
            r"0 \leq l_i \leq r_i \leq A_N \ (1 \leq i \leq Q)",
        ],
    ),
    "abc389_e": (
        r"N M" "\n" r"P_1 P_2 \ldots P_N",
        [
            r"1 \leq N \leq 2 \times 10^5",
            r"1 \leq M \leq 10^{18}",
            r"1 \leq P_i \leq 2 \times 10^9",
        ],
    ),
    "abc307_f": (
        r"N M"
        "\n"
        r"U_1 V_1 W_1"
        "\n"
        r"U_2 V_2 W_2"
        "\n"
        r"\vdots"
        "\n"
        r"U_M V_M W_M"
        "\n"
        r"K"
        "\n"
        r"A_1 A_2 \ldots A_K"
        "\n"
        r"D"
        "\n"
        r"X_1 X_2 \ldots X_D",
        [
            r"1 \leq N \leq 3 \times 10^5",
            r"0 \leq M \leq 3 \times 10^5",
            r"1 \leq U_i \lt V_i \leq N",
            "All (U_i,V_i) are different.",
            r"1 \leq W_i \leq 10^9",
            r"1 \leq K \leq N",
            r"1 \leq A_1 \lt A_2 \lt \cdots \lt A_K \leq N",
            r"1 \leq D \leq 3 \times 10^5",
            r"1 \leq X_i \leq 10^9",
        ],
    ),
}


def statement(task):
    fmt, clauses = STATEMENTS[task]
    return (
        '<div id="task-statement"><span class="lang-en">'
        "<section><h3>Constraints</h3><ul>"
        + "".join(f"<li>{clause}</li>" for clause in clauses)
        + "<li>All input values are integers.</li></ul></section>"
        + f"<section><h3>Input</h3><pre>{fmt}</pre></section></span></div>"
    ).encode()


def url(task, contest=ADT):
    return f"https://atcoder.jp/contests/{contest}/tasks/{task}"


@pytest.fixture
def models(monkeypatch):
    import atcoder_env.reviewed_constraints as registry

    # Production fingerprints are from the complete official English statements.
    # Match the minimal fixtures only in this test, without relaxing lookup.
    recipes = dict(catalog())
    for task in ("abc305_d", "abc307_f"):
        english = BeautifulSoup(statement(task), "html.parser").select_one(".lang-en")
        recipes[task] = dict(recipes[task], statement_sha256=statement_digest(english))
    monkeypatch.setattr(registry, "catalog", lambda: recipes)
    return recipes


def get_model(task):
    result = analyze_statement(statement(task), url(task), max_size=12)
    assert not result.unsupported
    assert result.method == ("parsed_structured" if task == "abc389_e" else "reviewed_schema")
    assert result.spec is not None
    assert result.recognized == result.constraints
    return result.spec


@pytest.mark.parametrize("task", ["abc305_d", "abc307_f"])
def test_reviewed_adt_alias_checks_fingerprint_and_contest(models, task):
    for contest in (ADT, task[:6]):
        result = analyze_statement(statement(task), url(task, contest))
        assert result.method == "reviewed_schema"
        assert result.spec is not None
    changed = statement(task).replace(b"</ul>", b"<li>Extra condition.</li></ul>")
    assert analyze_statement(changed, url(task)).spec is None
    assert analyze_statement(statement(task), url(task, "abc999")).spec is None


def validate(task, text, cap=None):
    lines = iter(text.splitlines())
    if task == "abc305_d":
        n = int(next(lines))
        a = list(map(int, next(lines).split()))
        q = int(next(lines))
        assert 3 <= n <= 199999 and n % 2 == 1
        assert len(a) == n and a[0] == 0 and a[-1] <= 10**9
        assert all(x < y for x, y in zip(a, a[1:], strict=False))
        assert 1 <= q <= 200000
        for _ in range(q):
            left, right = map(int, next(lines).split())
            assert 0 <= left <= right <= a[-1]
        counts = [n, q]
    elif task == "abc389_e":
        n, m = map(int, next(lines).split())
        p = list(map(int, next(lines).split()))
        assert 1 <= n <= 200000 and 1 <= m <= 10**18
        assert len(p) == n and all(1 <= x <= 2 * 10**9 for x in p)
        counts = [n]
    else:
        n, m = map(int, next(lines).split())
        assert 1 <= n <= 300000 and 0 <= m <= 300000
        edges = set()
        for _ in range(m):
            u, v, w = map(int, next(lines).split())
            assert 1 <= u < v <= n and 1 <= w <= 10**9
            assert (u, v) not in edges
            edges.add((u, v))
        k = int(next(lines))
        a = list(map(int, next(lines).split()))
        assert 1 <= k <= n and len(a) == k
        assert 1 <= a[0] <= a[-1] <= n
        assert all(x < y for x, y in zip(a, a[1:], strict=False))
        d = int(next(lines))
        x = list(map(int, next(lines).split()))
        assert 1 <= d <= 300000 and len(x) == d
        assert all(1 <= v <= 10**9 for v in x)
        counts = [n, m, k, d]
    assert next(lines, None) is None
    if cap is not None:
        assert max(counts) <= cap
    return counts


@pytest.mark.parametrize("task", list(STATEMENTS))
def test_adt_edge_and_benchmark_patterns(models, task):
    model = get_model(task)
    for case in model.edge_cases():
        validate(task, model.serialize(case), cap=12)
    for n in (model.size_min, model.effective_stress_max_size):
        for pattern in model.benchmark_patterns(n):
            # Limit secondary counts so the pattern tests remain small.
            from atcoder_env.structured_constraints import Choices

            case = model._make(Choices(123, pattern, size=n, cap=12), n)
            validate(task, model.serialize(case), cap=12)
    assert model.default_benchmark_sizes()[-1] == model.size_max


@pytest.mark.parametrize("task", list(STATEMENTS))
def test_adt_stress_strategy(models, task):
    model = get_model(task)

    @given(model.strategy())
    @settings(max_examples=30, deadline=None)
    def check(case):
        validate(task, model.serialize(case), cap=12)

    check()


@pytest.mark.parametrize("task", list(STATEMENTS))
def test_adt_maximum_benchmark_dimensions(models, task):
    model = get_model(task)
    case = model.benchmark_case(model.size_max, 123, pattern="constant_max")
    counts = validate(task, model.serialize(case))
    expected = {
        "abc305_d": [199999, 200000],
        "abc389_e": [200000],
        "abc307_f": [300000, 300000, 300000, 300000],
    }
    assert counts == expected[task]
