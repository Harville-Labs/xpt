"""Failed `expect()` calls held until their test ends, so one run reports all of them."""

from __future__ import annotations

import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import FrameType, TracebackType

LIMIT = 100
"""Failures one test may hold before the next one stops it, so an endless loop still ends."""


@dataclass(slots=True)
class Pending:
    failed: list[AssertionError] = field(default_factory=list)


_current: Pending | None = None


@contextmanager
def collecting() -> Generator[Pending]:
    """Hold every failure passed to `defer` while the block runs."""
    global _current
    previous, _current = _current, Pending()
    try:
        yield _current
    finally:
        _current = previous


def defer(failure: AssertionError) -> bool:
    """Hold `failure` with the traceback it would have had, or say that it must be raised."""
    __tracebackhide__ = True
    if _current is None or len(_current.failed) >= LIMIT:
        return False
    _current.failed.append(failure.with_traceback(_traceback(sys._getframe(1))))
    return True


def _traceback(frame: FrameType | None) -> TracebackType | None:
    """The stack from the hook that called the test down to `frame`, as a traceback."""
    found = None
    while frame is not None and not _calls_hooks(frame):
        found = TracebackType(found, frame, frame.f_lasti, frame.f_lineno)
        frame = frame.f_back
    return found


def _calls_hooks(frame: FrameType) -> bool:
    return str(frame.f_globals.get("__name__", "")).partition(".")[0] == "pluggy"
