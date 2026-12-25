"""The breaks worth making in Python source, found in its syntax tree and made in its text."""

from __future__ import annotations

import ast
import re
from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, field

from xpt.mutation.mutant import Kind, Mutant, shown

_COMPARISONS: dict[type[ast.cmpop], tuple[str, str]] = {
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.Is: ("is", "is not"),
    ast.IsNot: (r"is\s+not", "is"),
    ast.In: ("in", "not in"),
    ast.NotIn: (r"not\s+in", "in"),
}
_BOUNDARIES = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
_MATH: dict[type[ast.operator], tuple[str, str]] = {
    ast.Add: (r"\+", "-"),
    ast.Sub: ("-", "+"),
    ast.Mult: (r"\*", "/"),
    ast.Div: ("/", "*"),
    ast.FloorDiv: ("//", "*"),
    ast.Mod: ("%", "*"),
}
_TEXT = (ast.JoinedStr, ast.List, ast.Tuple, ast.ListComp, ast.Dict)
_LOGGERS = frozenset({"log", "logger", "logging", "warnings"})
_LOG_CALLS = frozenset({"debug", "info", "warning", "warn", "exception"})
_HOUSEKEEPING = frozenset({"close", "flush", "sleep", "cache_clear", "simplefilter"})
_TUNING = re.compile(
    r"check|text|capture_output|exist_ok|parents|missing_ok|ignore_errors|daemon|strict|slots"
    r"|frozen|kw_only|indent|timeout|stacklevel|maxsize|buffering|ensure_ascii|allow_nan"
)
_UNREACHABLE = frozenset({"NotImplementedError", "AssertionError", "KeyboardInterrupt"})
_ENVIRONMENT = re.compile(r"__name__|sys\.version_info|sys\.platform|os\.name|TYPE_CHECKING")
_SKIP_LINE = re.compile(rb"#\s*pragma:\s*no\s*(?:cover|mutate)")
_COMMENT = re.compile(rb"#[^\n]*")
_ATOMS = (ast.Name, ast.Call, ast.Attribute, ast.Subscript)


def mutants(path: str, source: bytes, lines: Collection[int] | None) -> list[Mutant]:
    """The breaks on `lines`, or on every line for None, in source order. Source that is not
    UTF-8 or doesn't parse has none."""
    try:
        source.decode("utf-8")
        tree = ast.parse(source)
    except (UnicodeDecodeError, SyntaxError, ValueError):
        return []
    reader = _Reader(path, source, lines)
    reader.block(tree.body)
    found = {(m.start, m.end, m.text): m for m in reader.found}
    return sorted(
        (m for m in found.values() if _parses(m.apply(source))), key=lambda m: (m.line, m.start)
    )


def _parses(source: bytes) -> bool:
    try:
        ast.parse(source)
    except (SyntaxError, ValueError):
        return False
    return True


@dataclass(slots=True)
class _Reader:
    path: str
    source: bytes
    wanted: Collection[int] | None
    found: list[Mutant] = field(default_factory=list)
    starts: list[int] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    depth: int = 0
    statement: int = 0

    def __post_init__(self) -> None:
        at = 3 if self.source.startswith(b"\xef\xbb\xbf") else 0
        for line in self.source[at:].splitlines(keepends=True):
            self.starts.append(at)
            at += len(line)

    def start(self, node: ast.expr | ast.stmt) -> int:
        return self.starts[node.lineno - 1] + node.col_offset

    def end(self, node: ast.expr | ast.stmt) -> int:
        if node.end_lineno is None or node.end_col_offset is None:
            raise ValueError(f"{self.path}:{node.lineno}: the parser gave no end for this code.")
        return self.starts[node.end_lineno - 1] + node.end_col_offset

    def code(self, node: ast.expr | ast.stmt) -> str:
        text = self.source[self.start(node) : self.end(node)].decode("utf-8")
        return " ".join(text.split())

    def add(
        self, node: ast.expr | ast.stmt, kind: Kind, start: int, end: int, text: str, advice: str
    ) -> None:
        """Keep a break of `node` that touches a wanted line. Code that runs with the module
        or class body has no function on the way to it."""
        first = self.source.count(b"\n", 0, start) + 1
        last = self.source.count(b"\n", 0, end) + 1
        touched = range(first, last + 1)
        if self.wanted is not None and not any(n in self.wanted for n in touched):
            return
        if any(_SKIP_LINE.search(self.line(n)) for n in {self.statement, *touched}):
            return
        new = text.encode()
        before, after = shown(self.source, start, end, new)
        self.found.append(Mutant(
            self.path,
            first,
            ".".join(self.names) or None,
            kind,
            start,
            end,
            new,
            frozenset({node.lineno, self.statement}),
            before,
            after,
            advice,
            runs_at_import=self.depth == 0,
        ))

    def line(self, number: int) -> bytes:
        if not 0 < number <= len(self.starts):
            return b""
        start = self.starts[number - 1]
        return self.source[start : self.source.find(b"\n", start) + 1 or len(self.source)]

    def swap(
        self,
        node: ast.expr | ast.stmt,
        kind: Kind,
        between: tuple[int, int],
        pattern: str,
        new: str,
        advice: str,
    ) -> None:
        """Replace the operator `pattern` in the source `between` two operands."""
        start, end = between
        gap = _COMMENT.sub(lambda c: b" " * len(c[0]), self.source[start:end])
        if operator := re.search(pattern.encode(), gap):
            self.add(node, kind, start + operator.start(), start + operator.end(), new, advice)

    def block(self, body: Sequence[ast.stmt]) -> None:
        for node in body:
            self.statement = node.lineno
            self.visit(node)

    def visit(self, node: ast.stmt) -> None:
        match node:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                self.function(node)
            case ast.ClassDef():
                if not any(_dotted(b).endswith("Protocol") for b in node.bases):
                    self.names.append(node.name)
                    self.block(node.body)
                    self.names.pop()
            case ast.If(test, body, orelse):
                if _ENVIRONMENT.search(self.code(test)):
                    if "TYPE_CHECKING" in self.code(test):
                        self.block(orelse)
                    return
                self.condition(test)
                self.block(body)
                self.block(orelse)
            case ast.While(test, body, orelse):
                if not isinstance(test, ast.Constant):
                    self.condition(test)
                self.block(body)
                self.block(orelse)
            case ast.For() | ast.AsyncFor():
                self.expression(node.iter)
                self.block(node.body)
                self.block(node.orelse)
            case ast.With() | ast.AsyncWith():
                for item in node.items:
                    self.expression(item.context_expr)
                self.block(node.body)
            case ast.Try() | ast.TryStar():
                self.block(node.body)
                for handler in node.handlers:
                    self.block(handler.body)
                self.block(node.orelse)
                self.block(node.finalbody)
            case ast.Match(subject, cases):
                self.expression(subject)
                for case in cases:
                    if case.guard is not None:
                        self.condition(case.guard)
                    self.block(case.body)
            case ast.Return(value) if value is not None:
                self.returned(node, value)
            case ast.Raise():
                self.raised(node)
            case ast.Expr(value):
                self.effect(node, value)
            case ast.Assign(targets, value):
                if not all(_is_setting(t) for t in targets):
                    self.expression(value, literal=True)
            case ast.AnnAssign(target, _, value) if value is not None:
                if not _is_setting(target) and _dotted(node.annotation) != "TypeAlias":
                    self.expression(value, literal=True)
            case ast.AugAssign(target, op, value):
                self.math(node, target, op, value)
                self.expression(value)

    def function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        marks = {_dotted(d).rpartition(".")[2] for d in node.decorator_list}
        if node.name == "__repr__" or marks & {"overload", "abstractmethod"}:
            return
        self.names.append(node.name)
        for default in (*node.args.defaults, *node.args.kw_defaults):
            if default is not None:
                self.expression(default, literal=True)
        self.depth += 1
        self.block(node.body)
        self.depth -= 1
        self.names.pop()

    def returned(self, node: ast.Return, value: ast.expr) -> None:
        name = self.names[-1] if self.names else "it"
        advice = f"check the value `{name}` returns here"
        before = len(self.found)
        self.expression(value, literal=True)
        if len(self.found) > before and isinstance(value, (ast.Constant, *_DECISIONS)):
            return
        new = "None"
        if isinstance(value, ast.Constant):
            if not isinstance(value.value, str) or not value.value:
                return
            new = '""'
        self.add(node, "return", self.start(value), self.end(value), new, advice)

    def raised(self, node: ast.Raise) -> None:
        error = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
        name = "" if error is None else _dotted(error).rpartition(".")[2]
        if name in _UNREACHABLE:
            return
        what = f"`{name}`" if name else "the exception"
        advice = f"add a case that must raise {what} here, with expect.raises(...)"
        self.add(node, "raise", self.start(node), self.end(node), "pass", advice)

    def effect(self, node: ast.Expr, value: ast.expr) -> None:
        inner = value.value if isinstance(value, ast.Await) else value
        if isinstance(inner, ast.Yield) and inner.value is not None:
            self.expression(inner.value)
            advice = f"check the values `{self.names[-1]}` yields"
            self.add(node, "return", self.start(inner.value), self.end(inner.value), "None", advice)
        elif isinstance(inner, ast.Call) and not _is_housekeeping(inner):
            advice = f"check what `{_dotted(inner.func) or 'this call'}(...)` changes"
            self.add(node, "call", self.start(node), self.end(node), "pass", advice)
            self.expression(inner)
        elif isinstance(inner, ast.YieldFrom):
            self.expression(inner.value)

    def condition(self, test: ast.expr) -> None:
        """The test of an `if`. One that is a plain value has nothing in it to flip, so it is
        negated whole."""
        self.expression(test)
        if isinstance(test, (*_ATOMS, ast.NamedExpr)):
            code = self.source[self.start(test) : self.end(test)].decode("utf-8")
            new = f"not {code}" if isinstance(test, _ATOMS) else f"not ({code})"
            self.add(test, "condition", self.start(test), self.end(test), new, self.both(test))

    def both(self, test: ast.expr) -> str:
        return f"check a result with `{_cut(self.code(test))}` true and one with it false"

    def expression(self, node: ast.expr, *, literal: bool = False) -> None:
        """The breaks inside an expression. `literal` says that a number or a bool here is a
        value the code uses, not part of something larger."""
        match node:
            case ast.Compare():
                self.compared(node)
            case ast.BoolOp(op, values):
                word, new = ("and", "or") if isinstance(op, ast.And) else ("or", "and")
                gap = (self.end(values[0]), self.start(values[1]))
                advice = f"add a case where only one side of `{_cut(self.code(node))}` is true"
                self.swap(node, "logic", gap, rf"\b{word}\b", new, advice)
                for operand in values:
                    self.operand(operand)
                return
            case ast.UnaryOp(ast.Not(), operand):
                gap = (self.start(node), self.start(operand))
                self.swap(node, "condition", gap, r"not\s*", "", self.both(operand))
            case ast.BinOp(left, op, right):
                self.math(node, left, op, right)
            case ast.IfExp(test, body, orelse):
                self.condition(test)
                self.expression(body, literal=literal)
                self.expression(orelse, literal=literal)
                return
            case ast.Constant(value) if literal:
                self.constant(node, value)
            case ast.Call():
                self.call(node)
                return
            case ast.Subscript(value, index):
                self.expression(value)
                self.expression(index, literal=True)
                return
            case ast.Slice():
                for part in (node.lower, node.upper):
                    if part is not None:
                        self.expression(part, literal=True)
                return
            case ast.UnaryOp(ast.USub(), operand):
                self.expression(operand, literal=literal)
                return
            case ast.JoinedStr() | ast.Constant():
                return
            case ast.Lambda(_, body):
                self.expression(body)
                return
            case ast.comprehension():
                return
        for child in _operands(node):
            if isinstance(child, ast.comprehension):
                self.expression(child.iter)
                for test in child.ifs:
                    self.condition(test)
            else:
                self.expression(child)

    def operand(self, node: ast.expr) -> None:
        """One side of an `and` or `or`. A test that notices the swapped operator also notices
        an operand turned around, so only a boundary is worth another break."""
        match node:
            case ast.UnaryOp(ast.Not(), inner):
                self.operand(inner)
            case ast.Compare() if not isinstance(node.ops[0], _BOUNDARIES):
                for side in (node.left, *node.comparators):
                    self.expression(side)
            case _:
                self.expression(node)

    def compared(self, node: ast.Compare) -> None:
        operands = [node.left, *node.comparators]
        for op, left, right in zip(node.ops, operands, operands[1:], strict=False):
            pattern, new = _COMPARISONS[type(op)]
            if pattern.isalpha():
                pattern = rf"\b{pattern}\b"
            if isinstance(op, _BOUNDARIES):
                advice = f"add a case where `{_cut(self.code(left))}` equals "
                advice += f"`{_cut(self.code(right))}`"
            else:
                advice = self.both(node)
            self.swap(node, "comparison", (self.end(left), self.start(right)), pattern, new, advice)

    def math(
        self, node: ast.expr | ast.stmt, left: ast.expr, op: ast.operator, right: ast.expr
    ) -> None:
        if type(op) not in _MATH or any(_is_text(n) for n in (left, right)):
            return
        pattern, new = _MATH[type(op)]
        advice = f"check a result that depends on `{_cut(self.code(node))}`"
        self.swap(node, "math", (self.end(left), self.start(right)), pattern, new, advice)

    def constant(self, node: ast.Constant, value: object) -> None:
        if isinstance(value, bool):
            new = str(not value)
        elif isinstance(value, int):
            new = str(value + 1)
        else:
            return
        advice = f"add a case whose result differs when `{self.code(node)}` here is `{new}`"
        self.add(node, "constant", self.start(node), self.end(node), new, advice)

    def call(self, node: ast.Call) -> None:
        if _is_housekeeping(node):
            return
        self.expression(node.func)
        for argument in node.args:
            self.expression(argument, literal=True)
        for keyword in node.keywords:
            tuned = keyword.arg is not None and _TUNING.fullmatch(keyword.arg)
            self.expression(keyword.value, literal=not tuned)


_DECISIONS = (ast.Compare, ast.BoolOp, ast.UnaryOp)


def _operands(node: ast.AST) -> Iterator[ast.expr | ast.comprehension]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.expr, ast.comprehension)):
            yield child


def _dotted(node: ast.AST) -> str:
    match node:
        case ast.Name(name):
            return name
        case ast.Attribute(value, name):
            head = _dotted(value)
            return f"{head}.{name}" if head else name
        case ast.Call(func):
            return _dotted(func)
        case ast.Subscript(value):
            return _dotted(value)
    return ""


def _is_text(node: ast.expr) -> bool:
    if isinstance(node, ast.BinOp):
        return _is_text(node.left) or _is_text(node.right)
    return isinstance(node, _TEXT) or (
        isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes))
    )


def _is_setting(target: ast.expr) -> bool:
    """A name written as a constant, such as `TIMEOUT` or `__all__`, whose value is a choice
    that a test would only repeat."""
    return isinstance(target, ast.Name) and (target.id.isupper() or target.id.startswith("__"))


def _is_housekeeping(call: ast.Call) -> bool:
    """A call whose removal changes no result: a log line, or closing and waiting."""
    parts = _dotted(call.func).split(".")
    if parts[-1] in _HOUSEKEEPING:
        return True
    if any(p.lower().strip("_") in _LOGGERS for p in parts[:-1]):
        return parts[-1] in _LOG_CALLS or parts[-1] in ("error", "critical", "log")
    return parts == ["print"] and any(
        k.arg == "file" and _dotted(k.value) == "sys.stderr" for k in call.keywords
    )


def _cut(code: str) -> str:
    return code if len(code) <= 60 else f"{code[:57]}..."
