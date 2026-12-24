from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

Kind = Literal["comparison", "logic", "condition", "return", "call", "raise", "constant", "math"]

REMOVED = "(removed)"


class MutateError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Mutant:
    """One break: the bytes `start` to `end` of `path` become `text`. `lines` are the lines a
    test has to run to reach it, and `runs_at_import` says they run when the module loads.
    `before` and `after` show it, and `advice` says what test would notice."""

    path: str
    line: int
    function: str | None
    kind: Kind
    start: int
    end: int
    text: bytes
    lines: frozenset[int]
    before: str
    after: str
    advice: str
    runs_at_import: bool = False

    def apply(self, source: bytes) -> bytes:
        return source[: self.start] + self.text + source[self.end :]


def by_turns(mutants: Iterable[Mutant]) -> list[Mutant]:
    """The first break of every line, then the second of every line, and so on, so a budget
    that runs out has still tried as many lines as it could."""
    turns: dict[int, list[Mutant]] = defaultdict(list)
    seen: dict[tuple[str, int], int] = defaultdict(int)
    for m in mutants:
        turns[seen[m.path, m.line]].append(m)
        seen[m.path, m.line] += 1
    return [m for turn in sorted(turns) for m in turns[turn]]


def shown(source: bytes, start: int, end: int, text: bytes) -> tuple[str, str]:
    """The line at `start` before and after the bytes up to `end` become `text`. Code over
    several lines shows its first and `...`."""
    first = source.rfind(b"\n", 0, start) + 1
    last = source.find(b"\n", end)
    tail = source[end : len(source) if last < 0 else last]
    before = (source[first:start] + source[start:end] + tail).decode("utf-8", "replace")
    after = (source[first:start] + text + tail).decode("utf-8", "replace")
    return _one_line(before), _one_line(after)


def _one_line(text: str) -> str:
    first, *rest = text.strip().splitlines() or [""]
    return f"{first.rstrip()} ..." if rest else first.rstrip()
