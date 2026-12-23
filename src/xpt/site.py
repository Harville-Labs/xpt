from __future__ import annotations

import ast
import hashlib
import itertools
import json
import linecache
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import CodeType, FrameType
from typing import Any

SiteKey = tuple[str, str, str, int] | tuple[str, str, str, int, str]


@dataclass(frozen=True, slots=True)
class CallSite:
    """A call in the source. `arg_sha` is the digest of its expected argument's text, or, when
    `file` names the file under the root that holds the expected value, of that file's bytes."""

    path: str
    qualname: str
    callee: str
    ordinal: int
    arg_sha: str
    line: int
    file: str = ""

    @property
    def key(self) -> SiteKey:
        """`file` is part of it, so one call that names a file per case is one site per file."""
        call = (self.path, self.qualname, self.callee, self.ordinal)
        return (*call, self.file) if self.file else call


@dataclass(frozen=True, slots=True)
class Unlocatable:
    reason: str
    path: str
    line: int


@dataclass(frozen=True, slots=True)
class WithItem:
    """The frame state of a call made as a `with` item, saved when the call ran.

    The frame moves on to the block before `__exit__` compares, so the call's position has
    to be kept from when the context manager was made.
    """

    f_code: CodeType
    f_lasti: int
    f_lineno: int
    f_globals: dict[str, Any]

    @classmethod
    def of(cls, frame: FrameType) -> WithItem:
        return cls(frame.f_code, frame.f_lasti, frame.f_lineno, frame.f_globals)


Frame = FrameType | WithItem


def locate(frame: Frame, root: Path) -> CallSite | Unlocatable:
    """Identify the call that `frame` is running, by function, ordinal, and argument text."""
    found = _running(frame, root)
    if isinstance(found, Unlocatable):
        return found
    path, qualname, source, calls, call, line = found
    return CallSite(path, qualname, callee(call), ordinal(calls, call), arg_sha(source, call), line)


def called_text(frame: Frame, root: Path) -> str | None:
    """What the first argument of the running call calls, as source text: `parse("x")` for
    `lambda: parse("x")`, `run()` for `run`. None when xpt cannot find the call."""
    found = _running(frame, root)
    if isinstance(found, Unlocatable) or not found[4].args:
        return None
    source, first = found[2], found[4].args[0]
    if isinstance(first, ast.Starred):
        return None
    if isinstance(first, ast.Lambda):
        return ast.get_source_segment(source, first.body)
    text = ast.get_source_segment(source, first)
    return None if text is None else f"{text}()"


_Running = tuple[str, str, str, list[ast.Call], ast.Call, int]


def _running(frame: Frame, root: Path) -> _Running | Unlocatable:
    code = frame.f_code
    filename = code.co_filename
    path = relative_path(filename, root)
    lineno, end_lineno, col, end_col = next(
        itertools.islice(code.co_positions(), frame.f_lasti // 2, None)
    )
    line = lineno or frame.f_lineno or 0

    def unlocatable(reason: str) -> Unlocatable:
        return Unlocatable(reason, path, line)

    linecache.checkcache(filename)
    source = "".join(linecache.getlines(filename, frame.f_globals))
    if not source or not Path(filename).is_file():
        return unlocatable(
            f"{path} has no source file; the comparison still runs, but xpt cannot rewrite it."
        )
    found_scopes = scopes(filename, source)
    if isinstance(found_scopes, SyntaxError):
        return unlocatable(
            f"{path} no longer parses ({found_scopes.msg}, line {found_scopes.lineno}). "
            "Fix the file and run the tests again."
        )
    qualname = _enclosing_qualname(code.co_qualname)
    calls = found_scopes.get(qualname, [])
    if col is None:
        found = _outermost_on_line(calls, line)
        if len(found) > 1:
            return unlocatable(
                f"{path}:{line} has {len(found)} calls and Python was run with "
                f"-X no_debug_ranges, so xpt cannot tell which one ran on line {line}. "
                "Run without -X no_debug_ranges, or put one expect() per line."
            )
    else:
        found = [c for c in calls if _span(c) == (lineno, end_lineno, col, end_col)]
    if not found:
        return unlocatable(
            f"{path}:{line} has no call in {qualname} where the running code expects one. "
            "The file probably changed after it was imported. Run the tests again."
        )
    if isinstance(frame, WithItem) and not in_with(found[0]):
        return unlocatable(
            f"{path}:{line} calls {callee(found[0])}() outside a with statement, so xpt "
            "cannot tell where the expected exception goes. Write it as the with item."
        )
    return path, qualname, source, calls, found[0], line


def callee(call: ast.Call) -> str:
    return ast.unparse(call.func)


def ordinal(calls: list[ast.Call], call: ast.Call) -> int:
    """Count the calls to the same callee before `call` in its scope."""
    name = callee(call)
    before = itertools.takewhile(lambda c: c is not call, calls)
    return sum(1 for c in before if callee(c) == name)


def find_call(calls: list[ast.Call], name: str, index: int) -> ast.Call | None:
    """Find the call that `ordinal` numbers `index` among the calls to `name`."""
    same = [c for c in calls if callee(c) == name]
    return same[index] if index < len(same) else None


_WITH_ITEM = "xpt_with_item"


def in_with(call: ast.Call) -> bool:
    """Whether `call` is an item of a `with` statement, so its expected argument is the first."""
    return getattr(call, _WITH_ITEM, False)


def expected_arg(call: ast.Call) -> ast.expr | None:
    """The expected argument: the second positional, or the first for a `with` item."""
    at = 0 if in_with(call) else 1
    if len(call.args) > at:
        return call.args[at]
    return next((k.value for k in call.keywords if k.arg == "expected"), None)


def arg_sha(source: str, call: ast.Call) -> str:
    expected = expected_arg(call)
    if expected is None:
        return ""
    segment = ast.get_source_segment(source, expected) or ""
    return hashlib.sha256(segment.encode("utf-8")).hexdigest()


def site_id(site: CallSite) -> str:
    return hashlib.sha256(json.dumps(list(site.key)).encode("utf-8")).hexdigest()


def short_ids(sites: Iterable[CallSite]) -> dict[SiteKey, str]:
    """Give each distinct site the shortest id prefix, at least 4 characters, unique in the set."""
    full = sorted({site_id(s): s.key for s in sites}.items())
    shared = [_common_prefix(a, b) for (a, _), (b, _) in itertools.pairwise(full)]
    ids: dict[SiteKey, str] = {}
    for i, (hex_id, key) in enumerate(full):
        before = shared[i - 1] if i > 0 else 0
        after = shared[i] if i < len(shared) else 0
        ids[key] = hex_id[: max(4, before + 1, after + 1)]
    return ids


def _common_prefix(a: str, b: str) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y), len(a))


def relative_path(filename: str, root: Path) -> str:
    if filename.startswith("<"):
        return filename
    path = Path(filename).resolve()
    try:
        return path.relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


_COMPREHENSION = re.compile(r"(?:\.<locals>)?\.?<(?:listcomp|setcomp|dictcomp|genexpr)>$")


def _enclosing_qualname(qualname: str) -> str:
    while (stripped := _COMPREHENSION.sub("", qualname)) != qualname:
        qualname = stripped
    return qualname or "<module>"


def _span(node: ast.expr) -> tuple[int, int | None, int, int | None]:
    return (node.lineno, node.end_lineno, node.col_offset, node.end_col_offset)


def _outermost_on_line(calls: list[ast.Call], line: int) -> list[ast.Call]:
    starting = [c for c in calls if c.lineno == line]
    inner = {id(n) for c in starting for n in ast.walk(c) if n is not c}
    return [c for c in starting if id(c) not in inner]


@lru_cache(maxsize=64)
def scopes(filename: str, source: str) -> dict[str, list[ast.Call]] | SyntaxError:
    try:
        tree = ast.parse(source, filename)
    except SyntaxError as error:
        return error
    return scopes_in(tree)


def scopes_in(tree: ast.Module) -> dict[str, list[ast.Call]]:
    scopes: dict[str, list[ast.Call]] = {}
    _collect(tree.body, "<module>", "", scopes)
    for calls in scopes.values():
        calls.sort(key=lambda c: (c.lineno, c.col_offset))
    return scopes


def _collect(
    nodes: Iterable[ast.AST], qualname: str, prefix: str, scopes: dict[str, list[ast.Call]]
) -> None:
    calls = scopes.setdefault(qualname, [])
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Call):
            calls.append(node)
        elif isinstance(node, ast.With | ast.AsyncWith):
            for item in node.items:
                if isinstance(item.context_expr, ast.Call):
                    setattr(item.context_expr, _WITH_ITEM, True)
        inner = _inner_scope(node)
        if inner is None:
            stack.extend(ast.iter_child_nodes(node))
            continue
        name, body, is_function = inner
        child = prefix + name
        _collect(body, child, child + (".<locals>." if is_function else "."), scopes)
        inside = {id(n) for n in body}
        stack.extend(n for n in ast.iter_child_nodes(node) if id(n) not in inside)


def _inner_scope(node: ast.AST) -> tuple[str, list[ast.AST], bool] | None:
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return node.name, list(node.body), True
    if isinstance(node, ast.ClassDef):
        return node.name, list(node.body), False
    if isinstance(node, ast.Lambda):
        return "<lambda>", [node.body], True
    return None
