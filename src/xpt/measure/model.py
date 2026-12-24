"""What each language's coverage tool answers for `xpt coverage`."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from xpt.environment import inherited
from xpt.languages.functions import Outline
from xpt.runners import Suite

Lines = Mapping[int, bool]
"""Whether each line of a file that holds code ran, by line number."""


class MeasureError(Exception):
    """Why a project's coverage can't be read, with what to do about it."""


@dataclass(frozen=True, slots=True)
class Changed:
    """A changed source file. `path` is relative to the repository."""

    path: str
    lines: frozenset[int]
    text: str
    outline: Outline

    def not_loaded(self) -> Lines:
        """The lines of a file that no test loaded, so its coverage tool lists none: the code
        in its functions."""
        return dict.fromkeys(self.outline.bodies(), False)


@dataclass(frozen=True, slots=True)
class Job:
    """One project to measure, and a directory for the tool's output that is deleted after."""

    root: Path
    suite: Suite
    changed: tuple[Changed, ...]
    scratch: Path

    @property
    def directory(self) -> Path:
        return self.root / self.suite.directory


@dataclass(frozen=True, slots=True)
class Measured:
    """The runner's exit code and the lines of each changed file it measured."""

    code: int
    files: Mapping[str, Lines]


def stream(command: Sequence[str], directory: Path, env: Mapping[str, str] | None = None) -> int:
    """Run `command` with its output on stderr and return its exit code."""
    try:
        child = subprocess.Popen(
            list(command),
            cwd=directory,
            env=inherited(**(env or {})),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    except OSError as error:
        raise MeasureError(f"can't run {command[0]}: {error.strerror or error}") from None
    if child.stdout is None:
        raise MeasureError(f"can't read the output of {command[0]}")
    for line in child.stdout:
        sys.stderr.write(line.decode("utf-8", "replace"))
        sys.stderr.flush()
    return child.wait()


def output(command: Sequence[str], directory: Path, env: Mapping[str, str] | None = None) -> str:
    """What `command` prints on stdout, with its stderr passed on. Raises MeasureError when it
    fails."""
    try:
        done = subprocess.run(
            list(command),
            cwd=directory,
            env=inherited(**(env or {})),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        raise MeasureError(f"can't run {command[0]}: {error.strerror or error}") from None
    if done.returncode != 0:
        name = " ".join([Path(command[0]).name, *command[1:2]])
        raise MeasureError(f"{name} failed with exit code {done.returncode}")
    return done.stdout
