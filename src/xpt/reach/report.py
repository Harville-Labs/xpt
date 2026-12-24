"""Print what `xpt affected` chose in each project."""

from __future__ import annotations

from collections.abc import Sequence

from xpt.reach.model import Selection
from xpt.value import Json

_NOUNS = {
    "test": ("test", "tests"),
    "file": ("test file", "test files"),
    "target": ("test target or package", "test targets or packages"),
    "package": ("package", "packages"),
}


def lines(found: Sequence[Selection]) -> list[str]:
    shown = []
    for s in found:
        name = (
            s.suite.runner if s.suite.directory == "." else f"{s.suite.runner} {s.suite.directory}"
        )
        since = "" if s.since is None else f" since {s.since}"
        if s.everything is not None:
            shown.append(f"{name}: every test: {s.everything}.")
        elif not s.tests:
            shown.append(f"{name}: nothing reaches the code changed{since}.")
        else:
            noun = _NOUNS[s.level][len(s.tests) != 1]
            verb = "reaches" if len(s.tests) == 1 else "reach"
            shown.append(f"{name}: {len(s.tests)} {noun} {verb} the code changed{since}:")
            width = max(len(p.test) for p in s.tests)
            shown += [f"  {p.test.ljust(width)}  {p.reason}" for p in s.tests]
    return shown


def to_json(found: Sequence[Selection]) -> dict[str, Json]:
    whole = [s for s in found if s.everything is not None]
    return {
        "since": next((s.since for s in found if s.since is not None), None),
        "all": bool(whole),
        "reason": whole[0].everything if whole else None,
        "tests": [
            {"id": p.test, "reason": p.reason, "directory": s.suite.directory}
            for s in found
            for p in s.tests
        ],
        "suites": [_suite(s) for s in found],
    }


def _suite(s: Selection) -> dict[str, Json]:
    return {
        "runner": s.suite.runner,
        "directory": s.suite.directory,
        "level": s.level,
        "since": s.since,
        "all": s.everything is not None,
        "reason": s.everything,
        "tests": [{"id": p.test, "reason": p.reason} for p in s.tests],
        "commands": [list(c.command) for c in s.commands],
    }
