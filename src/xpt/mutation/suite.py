"""The tests that `xpt mutate` runs against each break."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from xpt.mutation.mutant import Mutant, MutateError
from xpt.mutation.process import Finished, run
from xpt.mutation.project import environment

Outcome = Literal["caught", "survived", "stopped", "invalid"]
"""`stopped` is a break that made the tests run without end. `invalid` doesn't compile."""

SPARE_SECONDS = 5.0
SLOWDOWN = 4.0
LEAST_MEMORY = 2_000_000_000
_INVALID = {
    "go": re.compile(r"\[(?:build|setup) failed\]"),
    "cargo": re.compile(r"^error: could not compile", re.MULTILINE),
}
_STOPS_EARLY = {
    "go": ("-failfast",),
    "cargo": (),
    "vitest": ("--bail=1",),
    "bun": ("--bail",),
}
_UNCACHED = {"go": ("-count=1",)}
_TAIL = 30


class Suite(Protocol):
    @property
    def name(self) -> str:
        """The runner and its directory, such as `go tests in svc`."""
        ...

    def prepare(self, mutants: Sequence[Mutant]) -> None:
        """Run the tests on the unbroken copy. Raises MutateError when they fail."""
        ...

    def tests(self, mutant: Mutant) -> tuple[str, ...] | None:
        """The tests that reach the break, none when no test does, None for a runner that
        can't say, which runs them all."""
        ...

    def attempt(self, mutant: Mutant) -> Outcome:
        """Run the tests while the break is in the copy."""
        ...

    def recheck(self) -> tuple[str, ...]:
        """The tests that caught a break and now fail without one."""
        ...


def limit(seconds: float) -> float:
    """How long a run that took `seconds` unbroken may take with a break in it."""
    return SPARE_SECONDS + SLOWDOWN * seconds


def memory_limit(seen: int) -> int:
    return max(LEAST_MEMORY, 4 * seen)


def tail(output: str) -> str:
    return "\n".join(output.strip().splitlines()[-_TAIL:])


@dataclass(slots=True)
class WholeSuite:
    """A runner that says nothing about which test ran which line, so every break runs all of
    the project's tests, up to the first failure."""

    runner: str
    name: str
    command: tuple[str, ...]
    directory: Path
    _normal: Finished | None = field(default=None)

    def prepare(self, mutants: Sequence[Mutant]) -> None:
        first = self._run(self.command)
        if first.code != 0:
            raise MutateError(
                f"the {self.name} fail without any break, so xpt can't tell what a break "
                f"does. Fix them first.\n{tail(first.output)}"
            )
        again = self._run((*self.command, *_UNCACHED.get(self.runner, ())))
        if again.code != 0:
            raise MutateError(
                f"the {self.name} passed and then failed with no change, so they are "
                f"flaky. Fix them first.\n{tail(again.output)}"
            )
        self._normal = max(first, again, key=lambda f: f.seconds)

    def tests(self, mutant: Mutant) -> tuple[str, ...] | None:
        return None

    def attempt(self, mutant: Mutant) -> Outcome:
        assert self._normal is not None
        command = [a for a in self.command if a != "--no-fail-fast"]
        done = self._run(
            (*command, *_STOPS_EARLY.get(self.runner, ())),
            timeout=limit(self._normal.seconds),
            memory=memory_limit(self._normal.memory),
        )
        if done.stopped is not None:
            return "stopped"
        if done.code == 0:
            return "survived"
        invalid = _INVALID.get(self.runner)
        return "invalid" if invalid and invalid.search(done.output) else "caught"

    def recheck(self) -> tuple[str, ...]:
        assert self._normal is not None
        done = self._run(self.command, timeout=limit(self._normal.seconds))
        return () if done.code == 0 else (f"the {self.name}",)

    def _run(
        self, command: Sequence[str], timeout: float | None = None, memory: int | None = None
    ) -> Finished:
        env = environment(NO_COLOR="1")
        return run(command, self.directory, env, timeout=timeout, memory=memory)
