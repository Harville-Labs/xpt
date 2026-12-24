"""Every environment variable xpt reads in its own process, and what the commands it starts
inherit. `startup/sitecustomize.py` reads its own, since it loads before xpt can be imported."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

COVERAGE = "XPT_COVERAGE"
PROBE = "XPT_PROBE"
RUN_DIRECTORY = "XPT_RUN_DIR"
TRACEBACK = "XPT_TRACEBACK"
TRACER = "XPT_PROBE_TRACER"


@dataclass(frozen=True, slots=True)
class Environment:
    record: bool
    worker: str
    report: str | None
    run_directory: Path | None
    coverage: Path | None
    traceback: str | None
    tracer: str


def environment() -> Environment:
    return Environment(
        record=not os.environ.get("XPT_NO_RECORD"),
        worker=os.environ.get("PYTEST_XDIST_WORKER") or "main",
        report=os.environ.get("XPT_REPORT") or None,
        run_directory=_path(RUN_DIRECTORY),
        coverage=_path(COVERAGE),
        traceback=os.environ.get(TRACEBACK),
        tracer=os.environ.get(TRACER, "auto"),
    )


def inherited(**changes: str) -> dict[str, str]:
    """This process's environment with `changes`, for a command to start with."""
    return {**os.environ, **changes}


def forget_run_directory() -> None:
    """Keep the processes this one starts from joining the run `xpt test` created."""
    os.environ.pop(RUN_DIRECTORY, None)


def _path(name: str) -> Path | None:
    return Path(text) if (text := os.environ.get(name)) else None


def rustdoc() -> str:
    """The rustdoc that Cargo would run."""
    return os.environ.get("RUSTDOC", "rustdoc")
