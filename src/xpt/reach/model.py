"""What `xpt affected` and `xpt mutate` share: the tests a change can reach in one project."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from xpt.affected import Pick
from xpt.runners import Suite

Level = Literal["test", "file", "target", "package"]
"""How finely a project's tests can be chosen: a pytest test, a TypeScript test file, a Cargo
test target or package, or a Go package."""


class ReachError(Exception):
    """Why a project's tests can't be told apart, so all of them have to run."""


@dataclass(frozen=True, slots=True)
class Project:
    """One suite of the repository at `root`, and the directories of all its suites."""

    root: Path
    suite: Suite
    suites: tuple[Suite, ...]

    @property
    def directory(self) -> Path:
        return self.root / self.suite.directory


@dataclass(frozen=True, slots=True)
class Selection:
    """The tests of one project that can fail because of a change. `everything` is why all of
    them have to run, None when `tests` holds. `commands` runs the selection, and is empty when
    there is nothing to run."""

    suite: Suite
    level: Level
    tests: tuple[Pick, ...] = ()
    everything: str | None = None
    commands: tuple[Suite, ...] = ()
    since: str | None = None


def every(suite: Suite, level: Level, reason: str, since: str | None = None) -> Selection:
    return Selection(suite, level, (), reason, (suite,), since)
