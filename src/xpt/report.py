from __future__ import annotations

import difflib
from collections.abc import Sequence

from xpt.diff import ArrayCount, Change, Diff
from xpt.languages.table import for_path
from xpt.languages.unwritable import Unwritable
from xpt.options import PLAIN, Options
from xpt.path import format_path
from xpt.source import one_line
from xpt.value import Str, Value

MAX_CHANGES = 10
MAX_CHARS = 80
RAISES = "expect.raises()"


def missing(actual: Value, key: Value | None = None, call: str = "expect()") -> str:
    case = "" if key is None else f" for key={show(key)}"
    seen = "Raised" if call == RAISES else "Actual"
    return f"{call} has no expected value{case}. {seen}: {show(actual)}"


def mismatch(result: Diff, how: Options = PLAIN, call: str = "expect()") -> str:
    header = f"{call} mismatch ({label}):" if (label := how.label()) else f"{call} mismatch:"
    return "\n".join([header, *changes(result)])


def changes(
    result: Diff,
    *,
    limit: int | None = MAX_CHANGES,
    width: int | None = MAX_CHARS,
    labeled: bool = False,
    path: str = "",
) -> list[str]:
    """The diff's changes as indented lines, cut to `limit` changes; None lifts a limit.

    `labeled` names the sides left and right, for a diff of `assert left == right`. `path` is
    the test file, whose language the values are printed in.
    """
    shown = result.changes if limit is None else result.changes[:limit]
    hidden = len(result.changes) - len(shown)
    sides = ("left", "right") if labeled else ("expected", "actual")
    lines = [*map(_count, result.arrays)]
    for c in shown:
        found = line_diff(c)
        if found is None:
            lines.append(_sides(c, width) if labeled else _change(c, width, path))
        else:
            lines.append(f"  {format_path(c.path)}: lines differ, - {sides[0]} + {sides[1]}")
            body = head(found, None if limit is None else limit * 2)
            lines += [f"    {cut(line, width)}" for line in body]
    if hidden:
        lines.append(f"  ... {hidden} more changes")
    lines.append(f"  {len(result.changes)} changed, {result.unchanged} unchanged")
    return lines


def line_diff(c: Change) -> list[str] | None:
    """A unified diff with one line of context when both sides are strings and one spans
    lines, without the file headers. None for any other change."""
    expected, actual = c.expected, c.actual
    if not (isinstance(expected, Str) and isinstance(actual, Str)):
        return None
    if "\n" not in expected.v and "\n" not in actual.v:
        return None
    found = difflib.unified_diff(expected.v.splitlines(), actual.v.splitlines(), n=1, lineterm="")
    lines = list(found)[2:]
    return lines or None


def head(lines: Sequence[str], limit: int | None) -> list[str]:
    if limit is None or len(lines) <= limit:
        return list(lines)
    return [*lines[:limit], f"... {len(lines) - limit} more lines"]


def _count(a: ArrayCount) -> str:
    line = f"  {format_path(a.path)}: {a.differ} of {a.total} elements differ"
    if a.largest is None or a.at is None:
        return line
    return f"{line}, the largest by {a.largest:g} at {format_path(a.at)}"


def _change(c: Change, width: int | None, path: str) -> str:
    expected, actual = c.expected, c.actual
    if expected is not None and actual is not None:
        text = f"{show(expected, width, path)} -> {show(actual, width, path)}"
    elif expected is not None:
        text = f"removed {show(expected, width, path)}"
    elif actual is not None:
        text = f"added {show(actual, width, path)}"
    else:
        raise AssertionError(f"a change needs at least one side: {c!r}")
    return f"  {format_path(c.path)}: {text}"


def _sides(c: Change, width: int | None) -> str:
    left = "missing" if c.expected is None else show(c.expected, width)
    right = "missing" if c.actual is None else show(c.actual, width)
    return f"  {format_path(c.path)}: left {left}, right {right}"


def show(value: Value, width: int | None = MAX_CHARS, path: str = "") -> str:
    """`value` on one line, in the language of the file at `path`, or Python's without one."""
    language = for_path(path)
    if language is None:
        return cut(one_line(value), width)
    try:
        return cut(language.flat(value).replace("\n", "\\n"), width)
    except Unwritable:
        return cut(one_line(value), width)


def cut(text: str, width: int | None) -> str:
    if width is None or len(text) <= width:
        return text
    return f"{text[:width]}... ({len(text)} chars)"
