"""Turn the position another language's library recorded into a call site.

The library records only a path, a line, and a column where it has one, and saves a copy of
the file as it was during the run. Finding the call in that copy keeps every rule about
identity here, and lets a later command tell whether the call changed since.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

from xpt.languages.scan import Call, calls
from xpt.languages.table import Language, for_path
from xpt.site import CallSite, Unlocatable, relative_path

NO_SCOPE = "<file>"


def scope_name(call: Call) -> str:
    return " > ".join(call.scope) or NO_SCOPE


def call_sha(text: str, call: Call) -> str:
    """The digest of the whole call, so a call that moved into another's place never matches."""
    return hashlib.sha256(text[call.start : call.end].encode("utf-8")).hexdigest()


@lru_cache(maxsize=64)
def scanned(text: str, language: Language) -> list[Call]:
    return calls(text, language.syntax)


def locate(
    root: Path, recorded: str, source: Path, line: int, column: int | None
) -> CallSite | Unlocatable:
    path = relative_path(recorded, root)

    def lost(reason: str) -> Unlocatable:
        return Unlocatable(reason, path, line)

    language = for_path(path)
    if language is None:
        return lost(f"{path} is in a language xpt cannot rewrite.")
    try:
        text = source.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return lost(f"the run kept no readable copy of {path}. Run the tests again.")
    found = _at(text, language, line, column)
    if len(found) != 1:
        return lost(
            f"{path}:{line} has {len(found) or 'no'} calls xpt could have recorded there. "
            "Put one on the line, called by its own name."
        )
    [call] = found
    return CallSite(path, scope_name(call), call.callee, call.ordinal, call_sha(text, call), line)


def _at(text: str, language: Language, line: int, column: int | None) -> list[Call]:
    lines = text.split("\n")
    if not 1 <= line <= len(lines):
        return []
    start = sum(len(before) + 1 for before in lines[: line - 1])
    found = scanned(text, language)
    if column is not None:
        at = start + _index(lines[line - 1], column - 1, language)
        return [c for c in found if c.start <= at < c.open]
    end = start + len(lines[line - 1])
    return [
        c
        for c in found
        if start <= c.name <= end and c.callee.rpartition(".")[2] in language.callees
    ]


def _index(line: str, column: int, language: Language) -> int:
    if language.column != "utf-16":
        return column
    units = 0
    for i, char in enumerate(line):
        if units >= column:
            return i
        units += 2 if ord(char) > 0xFFFF else 1
    return len(line)
