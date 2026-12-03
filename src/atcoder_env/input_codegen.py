"""Generate readable input readers from the statement's explicit input-format AST."""

from __future__ import annotations

import ast
import builtins
import keyword
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup, Tag
from onlinejudge_template.analyzer import html as oj_html
from onlinejudge_template.analyzer import parser as oj_parser
from onlinejudge_template.analyzer import variables as oj_variables
from onlinejudge_template.analyzer.match import match_format
from onlinejudge_template.types import ItemNode, LoopNode, NewlineNode, SequenceNode

MAX_HTML_BYTES = 4 * 1024 * 1024
MAX_FORMAT_LENGTH = 16_384
MAX_AST_NODES = 512
MAX_DEPTH = 8
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*\Z")
_INTEGER_CLAUSE = re.compile(
    r"All (?:the )?(?:input values|values in (?:the )?input|inputs|given numbers|numbers in (?:the )?input) "
    r"are integers\.?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class InputCode:
    input_format: str | None = None
    body: str | None = None
    reason: str | None = None


class _Unsupported(ValueError):
    """The entire input cannot be rendered without guessing its structure or types."""


@dataclass(frozen=True)
class _Line:
    fields: tuple[ItemNode | LoopNode, ...]


@dataclass(frozen=True)
class _Repeat:
    loop: LoopNode
    statements: tuple


def _children(node):
    if isinstance(node, SequenceNode):
        return node.items
    if isinstance(node, LoopNode):
        return [node.body]
    return []


def _check_tree(tree) -> None:
    pending = [(tree, 0)]
    count = 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if count > MAX_AST_NODES or depth > MAX_DEPTH:
            raise _Unsupported("The input format exceeds the supported nesting or size limit")
        pending.extend((child, depth + 1) for child in _children(node))


def _has_newline(node) -> bool:
    return isinstance(node, NewlineNode) or any(_has_newline(child) for child in _children(node))


def _layout(tree) -> tuple:
    nodes = tree.items if isinstance(tree, SequenceNode) else [tree]
    statements = []
    fields = []
    for node in nodes:
        if isinstance(node, ItemNode):
            fields.append(node)
        elif isinstance(node, NewlineNode):
            if not fields:
                raise _Unsupported("Empty input-format lines require a manual reader")
            statements.append(_Line(tuple(fields)))
            fields = []
        elif isinstance(node, LoopNode):
            if _has_newline(node.body):
                if fields:
                    raise _Unsupported("A repeated block starts in the middle of an input line")
                statements.append(_Repeat(node, _layout(node.body)))
            else:
                if not isinstance(node.body, ItemNode):
                    raise _Unsupported("Repeated groups on one line require a manual reader")
                fields.append(node)
        else:
            raise _Unsupported("Unsupported input-format node")
    if fields:
        raise _Unsupported("The input format has an incomplete final line")
    if not statements:
        raise _Unsupported("The input format is empty")
    return tuple(statements)


def _expression(text: str) -> ast.expr:
    if len(text) > 256:
        raise _Unsupported("A repetition expression is too long")
    try:
        node = ast.parse(text, mode="eval").body
    except (SyntaxError, ValueError) as error:
        raise _Unsupported("Unsupported repetition expression") from error
    pending = [(node, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > 64 or depth > 12:
            raise _Unsupported("A repetition expression is too complex")
        if isinstance(item, ast.Name):
            if not _NAME.fullmatch(item.id):
                raise _Unsupported("Invalid input variable in a repetition expression")
        elif isinstance(item, ast.Constant):
            if type(item.value) is not int or abs(item.value) > 10**9:
                raise _Unsupported("A repetition constant is not a supported integer")
        elif isinstance(item, ast.BinOp) and isinstance(
            item.op, (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv)
        ):
            pending.extend([(item.left, depth + 1), (item.right, depth + 1)])
        elif isinstance(item, ast.UnaryOp) and isinstance(item.op, (ast.UAdd, ast.USub)):
            pending.append((item.operand, depth + 1))
        else:
            raise _Unsupported("Only integer arithmetic on earlier scalar counts is supported")
    return node


def _linear(node: ast.expr) -> tuple[dict[str, int], int]:
    if isinstance(node, ast.Name):
        return {node.id: 1}, 0
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return {}, node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        names, constant = _linear(node.operand)
        sign = -1 if isinstance(node.op, ast.USub) else 1
        return {name: sign * value for name, value in names.items()}, sign * constant
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
        left, constant = _linear(node.left)
        right, other = _linear(node.right)
        sign = -1 if isinstance(node.op, ast.Sub) else 1
        for name, value in right.items():
            left[name] = left.get(name, 0) + sign * value
        return {name: value for name, value in left.items() if value}, constant + sign * other
    raise _Unsupported("Only contiguous array indices are supported")


def _fields(statements):
    for statement in statements:
        if isinstance(statement, _Repeat):
            yield from _fields(statement.statements)
        else:
            for field in statement.fields:
                yield field.body if isinstance(field, LoopNode) else field


def _validate_layout(statements, declared) -> set[str]:
    known = set()
    counts = set()

    def count(loop):
        expression = _expression(str(loop.size))
        names = {node.id for node in ast.walk(expression) if isinstance(node, ast.Name)}
        if not names <= known:
            raise _Unsupported("A repetition count depends on an unread or repeated variable")
        counts.update(names)

    def item(field, loops):
        name = str(field.name)
        if not _NAME.fullmatch(name):
            raise _Unsupported("An input variable is not a supported identifier")
        if name.lower() in {"query", "queries", "case", "testcase", "test_case"}:
            raise _Unsupported("Query or test-case placeholders require their individual formats")
        declaration = declared[field.name]
        if len(field.indices) != len(loops) or len(declaration.dims) != len(loops):
            raise _Unsupported("Repeated fields must have one index per surrounding loop")
        for index, base, loop in zip(field.indices, declaration.bases, loops, strict=True):
            coefficients, offset = _linear(_expression(str(index)))
            base_names, base_value = _linear(_expression(str(base)))
            if base_names or coefficients != {str(loop.name): 1} or offset != base_value:
                raise _Unsupported(
                    "Only contiguous arrays in their declared index order are supported"
                )
        if not loops:
            known.add(name)

    def walk(block, loops):
        for statement in block:
            if isinstance(statement, _Repeat):
                count(statement.loop)
                walk(statement.statements, [*loops, statement.loop])
            else:
                if any(isinstance(field, LoopNode) for field in statement.fields):
                    if len(statement.fields) != 1:
                        raise _Unsupported("Mixed scalar/array input lines require a manual reader")
                    loop = statement.fields[0]
                    count(loop)
                    item(loop.body, [*loops, loop])
                else:
                    for field in statement.fields:
                        item(field, loops)

    walk(statements, [])
    return counts


def _mentioned(text: str, names: set[str]) -> set[str]:
    return {
        name
        for name in names
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9])", text)
    }


def _clauses(english: Tag) -> list[str]:
    result = []
    for heading in english.find_all("h3"):
        if heading.get_text(" ", strip=True) != "Constraints":
            continue
        section = heading.find_parent("section") or heading.parent
        entries = section.find_all("li") or section.find_all("p")
        result.extend(" ".join(entry.get_text(" ", strip=True).split()) for entry in entries)
    return result


def _explicit_types(english: Tag, names: set[str]) -> dict[str, str]:
    clauses = _clauses(english)
    types = {}
    for clause in clauses:
        if _INTEGER_CLAUSE.fullmatch(clause):
            types.update(dict.fromkeys(names, "int"))
        except_clause = re.fullmatch(
            r"All (?:the )?(?:input values|values in (?:the )?input|inputs) except (.+?) are integers\.?",
            clause,
            re.IGNORECASE,
        )
        if except_clause:
            excluded = _mentioned(except_clause[1], names)
            if excluded:
                types.update(dict.fromkeys(names - excluded, "int"))
    local = {}
    for clause in clauses:
        typed = re.match(r"(.+?)\s+(is|are|consists? of|contains?)\s+(.+)", clause, re.IGNORECASE)
        if not typed:
            continue
        subject, verb, predicate = typed.groups()
        # Index-domain annotations name counts, not additional typed subjects.
        subjects = re.sub(r"\([^)]*\)", " ", subject)
        subjects = re.sub(r"_\s*(?:\{[^{}]*\}|[A-Za-z0-9]+)", "", subjects)
        targets = _mentioned(subjects, names)
        if not targets:
            continue
        kind = None
        # Prefer the described type over words about its representation: a
        # three-digit integer is numeric; a string representing an integer is not.
        description = re.search(
            r"\b(strings?|characters?|integers?|real numbers?|floating[- ]point numbers?)\b",
            predicate,
            re.IGNORECASE,
        )
        if description:
            noun = description[1].lower()
            if noun.startswith("integer"):
                kind = "int"
            elif noun.startswith(("real", "floating")):
                kind = "float"
            else:
                kind = "str"
        elif re.search(r"\b(?:letters?|digits?)\b", predicate, re.IGNORECASE):
            kind = "str"
        elif re.search(
            r"\b(?:strings?|characters?)\b", subject, re.IGNORECASE
        ) or verb.lower().startswith("consist"):
            kind = "str"
        if kind is not None:
            for name in targets:
                if name in local and local[name] != kind:
                    raise _Unsupported(f"Conflicting explicit types for {name}")
                local[name] = kind
    types.update(local)
    return types


def _infer_types(english: Tag, tree, declared, counts: set[str]) -> dict[str, str]:
    names = {str(name) for name in declared}
    explicit = _explicit_types(english, names)
    inferred = {}
    samples = []
    for heading in english.find_all("h3"):
        if not re.fullmatch(r"Sample Input\s*\d+", heading.get_text(" ", strip=True)):
            continue
        section = heading.find_parent("section") or heading.parent
        pre = section.find("pre")
        if pre is not None:
            text = pre.get_text().replace("\r\n", "\n").strip("\r\n") + "\n"
            if len(text) <= 65_536 and len(text.split()) <= 4096:
                samples.append(text)
    for sample in samples[:5]:
        try:
            matched = match_format(tree, sample, variables=declared)
        except Exception as error:
            raise _Unsupported(
                "An official sample does not match the parsed input format"
            ) from error
        for name, values in matched.items():
            for value in values.values():
                kind = (
                    "int"
                    if isinstance(value, int)
                    else "float"
                    if isinstance(value, float)
                    else "str"
                )
                previous = inferred.get(str(name))
                if previous == "str" or kind == "str":
                    kind = "str"
                elif previous == "float":
                    kind = "float"
                inferred[str(name)] = kind
    types = {**inferred, **explicit}
    for name in counts:
        if types.get(name, "int") != "int":
            raise _Unsupported(f"Repetition count {name} is not an integer")
        types[name] = "int"
    unknown = sorted(names - types.keys())
    if unknown:
        raise _Unsupported("Input types are not established for: " + ", ".join(unknown))
    return types


class _Names:
    def __init__(self, declared):
        self.used = (
            set(dir(builtins))
            | set(keyword.kwlist)
            | {"input", "inp", "ii", "mi", "li", "solve", "sys", "NamedTuple", "_"}
        )
        self.mapping = {str(name): self.fresh(str(name).lower()) for name in declared}

    def fresh(self, candidate: str) -> str:
        base = candidate
        suffix = 2
        if candidate in self.used:
            candidate = base + "_"
        while candidate in self.used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        self.used.add(candidate)
        return candidate

    def expression(self, value: str) -> str:
        class Rename(ast.NodeTransformer):
            def visit_Name(inner, node):
                return ast.copy_location(ast.Name(id=self.mapping[node.id], ctx=ast.Load()), node)

        return ast.unparse(Rename().visit(_expression(value)))


def _read(kind: str, *, array: bool = False) -> str:
    if kind == "int":
        return "li()" if array else "ii()"
    if kind == "float":
        return "list(map(float, input().split()))" if array else "float(input())"
    return "input().split()" if array else "inp()"


def _render(statements, declared, types: dict[str, str]) -> str:
    names = _Names(declared)
    output = []

    def emit(line, indent):
        output.append("    " * indent + line)

    def line(statement, collectors, indent):
        fields = statement.fields
        if isinstance(fields[0], LoopNode):
            field = fields[0].body
            name = str(field.name)
            expression = _read(types[name], array=True)
            target = collectors.get(name)
            emit(
                f"{target}.append({expression})"
                if target
                else f"{names.mapping[name]} = {expression}",
                indent,
            )
            return
        originals = [str(field.name) for field in fields]
        targets = [
            names.fresh(names.mapping[name] + "_value")
            if name in collectors
            else names.mapping[name]
            for name in originals
        ]
        kinds = [types[name] for name in originals]
        if len(fields) == 1:
            expression = _read(kinds[0])
        elif len(set(kinds)) == 1:
            expression = _read(kinds[0], array=True)
        else:
            expression = "input().split()"
        emit(f"{', '.join(targets)} = {expression}", indent)
        if len(set(kinds)) > 1:
            for target, kind in zip(targets, kinds, strict=True):
                if kind != "str":
                    emit(f"{target} = {kind}({target})", indent)
        for name, target in zip(originals, targets, strict=True):
            if name in collectors:
                emit(f"{collectors[name]}.append({target})", indent)

    def walk(block, collectors, indent):
        for statement in block:
            if isinstance(statement, _Line):
                line(statement, collectors, indent)
                continue
            originals = [str(field.name) for field in _fields(statement.statements)]
            current = {
                name: names.fresh(names.mapping[name] + "_row")
                if name in collectors
                else names.mapping[name]
                for name in originals
            }
            count = names.expression(str(statement.loop.size))
            simple = statement.statements[0] if len(statement.statements) == 1 else None
            if isinstance(simple, _Line) and len(simple.fields) == 1:
                field = simple.fields[0]
                item = field.body if isinstance(field, LoopNode) else field
                name = str(item.name)
                expression = _read(types[name], array=isinstance(field, LoopNode))
                emit(f"{current[name]} = [{expression} for _ in range({count})]", indent)
            else:
                for target in current.values():
                    emit(f"{target} = []", indent)
                emit(f"for _ in range({count}):", indent)
                walk(statement.statements, current, indent + 1)
            for name in originals:
                if name in collectors:
                    emit(f"{collectors[name]}.append({current[name]})", indent)

    walk(statements, {}, 0)
    return "\n".join(output)


def analyze_input(html: bytes, url: str) -> InputCode:
    """Return a complete input reader, or an explanation without partial generated code."""
    input_format = None
    try:
        if len(html) > MAX_HTML_BYTES:
            raise _Unsupported("Statement HTML exceeds the 4 MiB limit")
        soup = BeautifulSoup(html, "html.parser")
        sections = soup.select(".lang-en")
        if len(sections) != 1:
            raise _Unsupported("A single English .lang-en statement section is required")
        english = sections[0]
        headings = [h for h in english.find_all("h3") if h.get_text(" ", strip=True) == "Input"]
        if len(headings) != 1:
            raise _Unsupported("A single English Input section is required")
        section = headings[0].find_parent("section") or headings[0].parent
        if len(section.find_all("pre")) != 1:
            raise _Unsupported("Multiple input-format blocks require a manual reader")
        input_format = oj_html.parse_input_format_string(str(english).encode("utf-8"), url=url)
        if len(input_format) > MAX_FORMAT_LENGTH:
            raise _Unsupported("Input format exceeds the length limit")
        tree = oj_parser.run(input_format)
        _check_tree(tree)
        declared = oj_variables.list_declared_variables(tree)
        if not declared:
            raise _Unsupported("No input variables were found")
        statements = _layout(tree)
        counts = _validate_layout(statements, declared)
        types = _infer_types(english, tree, declared, counts)
        body = _render(statements, declared, types)
        compile(
            "def solve():\n" + "\n".join("    " + line for line in body.splitlines()) + "\n",
            "<generated-input>",
            "exec",
        )
        return InputCode(input_format=input_format, body=body)
    except _Unsupported as error:
        return InputCode(input_format=input_format, reason=str(error))
    except Exception as error:
        return InputCode(
            input_format=input_format,
            reason=f"Input format could not be analyzed: {type(error).__name__}: {error}",
        )
