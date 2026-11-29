"""Render statement-specific guidance without treating partial analysis as a generator."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup
from onlinejudge_template.analyzer import parser as oj_parser
from onlinejudge_template.analyzer import variables as oj_variables

from atcoder_env.constraint_parser import (
    ConstraintAnalysis,
    _endpoint,
    _normalize,
    _parse_math,
)

GUIDANCE_START = "# BEGIN AC CONSTRAINT GUIDANCE"
GUIDANCE_END = "# END AC CONSTRAINT GUIDANCE"


def _declarations(input_format: str | None) -> list[dict]:
    """Use declared input variables, falling back to explicit input var tags."""
    if not input_format:
        return []
    try:
        declared = oj_variables.list_declared_variables(oj_parser.run(input_format))
    except Exception:
        declared = {}
    records = []
    for name, variable in declared.items():
        name = str(name)
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            continue
        dimensions = list(map(str, variable.dims))
        suffix = "_i" if len(dimensions) == 1 else "_{i,j}" if len(dimensions) == 2 else "_{...}"
        records.append(
            {
                "name": name,
                "display_name": name + suffix if dimensions else name,
                "kind": "array" if dimensions else "scalar",
                "dimensions": dimensions,
            }
        )
    if records:
        return records

    # Never tokenize arbitrary prose or LaTeX commands as input parameters.
    seen = {}
    soup = BeautifulSoup(input_format, "html.parser")
    for tag in soup.find_all("var"):
        text = tag.get_text().strip()
        if "\\" in text:
            # Command arguments may contain prose; do not turn their words into fields.
            continue
        for token in text.split():
            match = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)(?:_(\{[^{}]+\}|[A-Za-z0-9]+))?", token)
            if not match:
                continue
            name, index = match.groups()
            if name in seen:
                continue
            seen[name] = {
                "name": name,
                "display_name": name + "_i" if index else name,
                "kind": "indexed" if index else "scalar",
                "dimensions": [],
            }
    return list(seen.values())


def _mentions(clause: str, name: str) -> bool:
    """Associate lexical references only; this does not interpret a condition."""
    return (
        re.search(r"(?<![A-Za-z0-9_\\])" + re.escape(name) + r"(?![A-Za-z0-9])", clause) is not None
    )


def _constant_bounds(record: dict, clauses: list[str]) -> tuple[int | None, int | None]:
    """Extract only unconditional comparisons against safely parsed constants."""
    name = re.escape(record["name"])
    variable = name if record["kind"] == "scalar" else name + r"_\{?[A-Za-z]\}?"
    lower, upper = [], []
    for clause in clauses:
        normalized = re.sub(r"\s*_\s*", "_", _normalize(clause)).removesuffix(".").strip()
        parts = re.split(r"(<=|>=|<|>)", normalized)
        if not 3 <= len(parts) <= 9 or len(parts) % 2 != 1:
            continue
        try:
            # A trailing index restriction or prose must not make a prefix bound
            # appear unconditional. Accept the whole comparison or none of it.
            for operand in parts[::2]:
                _parse_math(operand.strip())
        except ValueError:
            continue
        for offset in range(1, len(parts), 2):
            left, op, right = (piece.strip() for piece in parts[offset - 1 : offset + 2])
            if op in (">", ">="):
                left, right = right, left
                op = "<" if op == ">" else "<="
            if re.fullmatch(variable, left):
                expression, is_lower = right, False
            elif re.fullmatch(variable, right):
                expression, is_lower = left, True
            else:
                continue
            try:
                value = _endpoint(_parse_math(expression), lower=is_lower, strict=op == "<")
            except ValueError:
                continue
            if type(value) is int:
                (lower if is_lower else upper).append(value)
    return (max(lower) if lower else None, min(upper) if upper else None)


def parameter_guidance(analysis: ConstraintAnalysis) -> list[dict]:
    """List input symbols and their source clauses, keeping unknown bounds unset."""
    result = []
    for record in _declarations(analysis.input_format):
        associated = [
            (index, clause)
            for index, clause in enumerate(analysis.constraints, 1)
            if _mentions(clause, record["name"])
        ]
        minimum, maximum = _constant_bounds(record, [clause for _, clause in associated])
        result.append(
            {
                **record,
                "constraints": [clause for _, clause in associated],
                "constraint_ids": [f"C{index}" for index, _ in associated],
                "min": minimum,
                "max": maximum,
            }
        )
    return result


def _setting_targets(spec) -> dict[str, list[str]]:
    """Point to the actual authoritative configuration, not a duplicate copy."""
    targets: dict[str, list[str]] = {}

    def add(name, text):
        if name:
            targets.setdefault(name, []).append(text)

    if spec is None:
        return targets
    if hasattr(spec, "vertex_name"):
        add(spec.vertex_name, "constraints.toml [vertices].min / .max")
        add(spec.edge_name, "constraints.toml [edges].min / .max")
        for name in (spec.source_name, spec.target_name):
            add(
                name,
                "constraints.toml [vertices].min / .max; "
                f"endpoint bounds are fixed to 1..{spec.vertex_name} by the graph model",
            )
        add(
            spec.label_name,
            "constraints.toml [edges].min / .max; "
            f"label bounds are fixed to 1..{spec.edge_name} by the graph model",
        )
    else:
        add(spec.size_name, "constraints.toml [size].min / .max")
    if hasattr(spec, "values_name"):
        add(spec.values_name, "constraints.toml [values].min / .max / .min_distinct")
    if hasattr(spec, "string_name"):
        add(spec.string_name, "constraints.toml [string].alphabet; length comes from [size]")

    def walk(node, path):
        if isinstance(node, dict):
            if "name" in node and "lo" in node and "hi" in node:
                add(
                    node["name"],
                    f"constraints.toml [structured].steps JSON {path}.lo / .hi "
                    f"(currently {node['lo']!r} .. {node['hi']!r})",
                )
            for key, value in node.items():
                walk(value, path + "." + key)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")

    if hasattr(spec, "steps"):
        walk(spec.steps, "$")
    return targets


def render_guidance(
    analysis: ConstraintAnalysis,
    url: str,
    max_size: int,
    *,
    supported: bool = False,
    custom: bool = False,
) -> str:
    """Build a replaceable comment-only guide safe to prepend to custom code."""
    lines = [
        GUIDANCE_START,
        "# Problem-specific input and settings",
        "# This block records the statement at import time.",
    ]

    def comment(text=""):
        # Every line from a statement remains a comment, including embedded newlines.
        lines.extend("# " + line if line else "#" for line in str(text).split("\n"))

    comment("Source: " + url)
    comment()
    comment("INPUT FORMAT (preserve line order and repeated row counts):")
    if analysis.input_format:
        text = BeautifulSoup(analysis.input_format, "html.parser").get_text().strip()
        for line in text.splitlines():
            comment("  " + line)
    else:
        comment("  TODO: Copy the Input section from the problem statement.")
    comment()
    comment("PARAMETERS AND CORRESPONDING OFFICIAL CONSTRAINTS:")
    parameters = parameter_guidance(analysis)
    targets = _setting_targets(analysis.spec) if supported else {}
    if not parameters:
        comment("  TODO: List every input parameter; variable extraction was unsuccessful.")
    for parameter in parameters:
        name = parameter["name"]
        shape = parameter["kind"]
        if parameter["dimensions"]:
            shape += "; shape " + " x ".join(parameter["dimensions"])
        comment(f"  {parameter['display_name']} ({shape})")
        for label, clause in zip(
            parameter["constraint_ids"], parameter["constraints"], strict=True
        ):
            comment(f"    [{label}] {clause}")
        if not parameter["constraints"]:
            comment("    No direct variable-name match; check the complete constraint list below.")
        if supported:
            for target in targets.get(name, ["constraints.toml; inspect the matching input field"]):
                comment("    Edit: " + target)
        elif custom:
            comment(
                "    Edit: this field's generation in existing strategy(), edge_cases(), "
                "and benchmark_case(); check counts and row order in serialize()."
            )
        else:
            comment(
                f'    Edit: PARAMETERS["{name}"]["min"] / ["max"] '
                f"(prefilled: {parameter['min']!r} .. {parameter['max']!r})"
            )
    comment()
    comment("ALL OFFICIAL CONSTRAINTS (including global and cross-field conditions):")
    for index, clause in enumerate(analysis.constraints, 1):
        comment(f"  [C{index}] {clause}")
    if not analysis.constraints:
        comment("  TODO: Copy every condition from the Constraints section.")
    if analysis.unsupported:
        comment()
        comment("UNRESOLVED CONDITIONS (must be implemented before testing):")
        for condition in analysis.unsupported:
            comment("  - " + condition)
    comment()
    if not supported:
        comment("If constraints.toml already exists, ac bench still uses it for automatic sizes.")
        comment("Review/update its size settings or specify --sizes explicitly.")
        comment()
    if supported:
        comment(f"Small stress-test size cap: constraints.toml [testing].max_size = {max_size}.")
        comment("Official bounds above are separate from this local brute-force testing cap.")
        if analysis.spec is not None:
            comment(f"benchmark_case(size, seed): size controls {analysis.spec.size_name}.")
        if hasattr(analysis.spec, "steps"):
            comment("The JSON paths above refer to the decoded [structured].steps value.")
            comment("For the primary size, keep [size] and its structured field bounds consistent.")
    elif custom:
        comment("Existing generator code is preserved; this guide is source information,")
        comment("not active configuration. Review settings inside the existing functions.")
        comment(
            f"The requested import stress cap was {max_size}; apply an appropriate cap "
            "in strategy() for the brute-force oracle."
        )
        comment("1. Match existing field bounds and relationships to every official condition.")
        comment("2. Update strategy(), serialize(), edge_cases(), and benchmark_case() as needed.")
        comment("3. Implement every unresolved condition before using the generator.")
    else:
        comment(f"Small stress-test size cap: STRESS_MAX_SIZE = {max_size} (local setting).")
        comment("None means a bound could not be inferred; it is not an unbounded domain.")
        comment("Bounds alone do not implement dependent counts, strings, graphs, or relations.")
        comment("1. Review PARAMETERS and every official condition above.")
        comment("2. Implement strategy(), serialize(), edge_cases(), and benchmark_case().")
        comment("3. Set CASES_CONFIGURED = True only after all required hooks are complete.")
    lines.append(GUIDANCE_END)
    return "\n".join(lines) + "\n\n"


def render_manual_cases(analysis: ConstraintAnalysis, url: str, max_size: int) -> str:
    """Render an intentionally incomplete, problem-specific editable generator."""
    parameters = parameter_guidance(analysis)
    entries = []
    for parameter in parameters:
        refs = ", ".join(parameter["constraint_ids"]) or "see all official constraints above"
        entries.append(f"    # {parameter['display_name']}: {refs}")
        entries.append(
            f"    {parameter['name']!r}: "
            f"{{'min': {parameter['min']!r}, 'max': {parameter['max']!r}}},"
        )
    configuration = (
        "# Fill unknown endpoints and implement all relationships from the guide above.\n"
        "PARAMETERS = {\n" + "\n".join(entries) + "\n}\n\n"
        "# Limit only input dimensions used by the brute-force oracle, not all numeric values.\n"
        f"STRESS_MAX_SIZE = {max_size}\n\n"
        "# Set True after implementing and reviewing every required hook below.\n"
        "CASES_CONFIGURED = False\n"
    )
    return (
        render_guidance(analysis, url, max_size)
        + '"""Editable problem-specific generator; complete the TODO hooks before use."""\n\n'
        + "from hypothesis import strategies as st\n\n\n"
        + configuration
        + '''

def integer_bounds(name: str) -> tuple[int, int]:
    """Read one configured integer range; dependent bounds need custom code."""
    lower, upper = PARAMETERS[name]["min"], PARAMETERS[name]["max"]
    if type(lower) is not int or type(upper) is not int or lower > upper:
        raise ValueError(
            f"Configure PARAMETERS[{name!r}]['min'/'max'] using the official constraints; "
            "dependent bounds must be implemented using the current case."
        )
    return lower, upper


def integer_strategy(name: str):
    """Use the editable numeric settings when building a complete input strategy."""
    return st.integers(*integer_bounds(name))


def strategy():
    # TODO: Combine integer_strategy("VARIABLE") values into one complete case.
    # For each size, cap only the stress dimension with STRESS_MAX_SIZE.
    # Derive array lengths/row counts and enforce every cross-field condition.
    raise NotImplementedError("Implement strategy() using PARAMETERS and the official input format")


def serialize(case) -> str:
    # TODO: Convert the complete case to exactly the INPUT FORMAT above.
    # Include derived counts, preserve row order, and finish each line with a newline.
    raise NotImplementedError("Implement serialize(case) for this problem's input format")


def edge_cases():
    # TODO: Return valid small cases covering bounds, equality, and special structures.
    # Include large numeric endpoint values while keeping input dimensions small.
    raise NotImplementedError("Implement edge_cases() using the official constraints")


def benchmark_case(size: int, seed: int):
    # TODO: Decide which input dimension size controls; derive all dependent counts.
    # Use random.Random(seed) for reproducibility and apply PARAMETERS to field values.
    raise NotImplementedError("Implement benchmark_case(size, seed) for this problem")


# Optional: benchmark_patterns(size) lists useful distributions.
# Optional: benchmark_strategy(max_size, seed, pattern=...) supports failure shrinking.
'''
    )
