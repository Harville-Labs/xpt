"""What each call site has done in this process. A call that passes for one case and fails for
another has no value that suits both, and the run shows that only if it holds the pass too."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from xpt import record
from xpt.record import Observation, Observed, Recorder
from xpt.site import Frame
from xpt.unsupported import UnsupportedValue
from xpt.value import Value


def passed(frame: Frame, expected: Callable[[], Value], file: str = "") -> None:
    """Note a passing call, and record it when the same call failed for another case."""
    rec = record.recorder
    if not rec.enabled:
        return
    seen = _seen(rec, frame, file)
    if seen.passed is None:
        seen.passed = (rec.test or frame.f_code.co_qualname, expected)
        _record_both(rec, seen)


def failed(frame: Frame, observation: Observation, file: str = "") -> None:
    """Note a recorded mismatch, and record the pass of the same call for another case."""
    rec = record.recorder
    if not rec.enabled:
        return
    seen = _seen(rec, frame, file)
    if seen.failed is None:
        seen.failed = observation
        _record_both(rec, seen)


def _seen(rec: Recorder, frame: Frame, file: str) -> Observed:
    return rec.calls.setdefault((frame.f_code, frame.f_lasti, file), Observed())


def _record_both(rec: Recorder, seen: Observed) -> None:
    if seen.passed is None or seen.failed is None:
        return
    test, expected = seen.passed
    try:
        value = expected()
    except UnsupportedValue:
        return
    rec.record(
        replace(seen.failed, test=test, status="passed", expected=value, actual=value, detail="")
    )
