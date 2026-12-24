"""Make each break in a copy of the project, run the tests that reach it, and keep the breaks
no test noticed."""

from __future__ import annotations

import contextlib
import os
import signal
import sys
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from types import FrameType

from xpt import runners
from xpt.languages.table import for_path
from xpt.mutation import python, scanned
from xpt.mutation.mutant import Mutant, MutateError, by_turns
from xpt.mutation.project import Copy, copied
from xpt.mutation.pytests import PytestSuite
from xpt.mutation.select import Targets, targets
from xpt.mutation.suite import Outcome, Suite, WholeSuite
from xpt.reach.select import Reach

BUDGET = 30.0
_RUNNERS = {
    "Python": ("pytest",),
    "TypeScript": ("vitest", "bun"),
    "Go": ("go",),
    "Rust": ("cargo",),
}


@dataclass(frozen=True, slots=True)
class Survivor:
    """A break no test noticed. `tests` are the ones that ran, or the suite's name for a
    runner that can't say which tests reach a line."""

    mutant: Mutant
    tests: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Mutation:
    """What `xpt mutate` found. `made` counts the breaks it could make, and every one is in
    exactly one of `outcomes`, `unreached`, and `left_out`. `unreached` are on lines no test
    runs, and `left_out` were not tried before the time was up. `untested` names the files
    with no test runner, and `unstable` the tests that caught a break and then failed without
    one, so what they caught is in doubt."""

    since: str | None
    files: int
    budget: float
    seconds: float
    made: int
    outcomes: Counter[Outcome]
    survivors: tuple[Survivor, ...]
    unreached: tuple[Mutant, ...]
    left_out: int
    untested: tuple[str, ...]
    unstable: tuple[str, ...]
    interrupted: bool = False


def mutate(
    root: Path,
    paths: Sequence[str] = (),
    *,
    since: str | None = None,
    everything: bool = False,
    budget: float = BUDGET,
    command: Sequence[str] = (),
    say: Callable[[str], None] = lambda line: None,
) -> Mutation:
    """Break the changed lines under `root`, one at a time, for up to `budget` seconds.

    Raises MutateError outside a git repository, for a path that doesn't exist, and when the
    tests fail or are flaky without a break.
    """
    root = root.resolve()
    chosen = targets(root, paths, since, everything)
    mutants = {p: _breaks(root, p, lines) for p, lines in chosen.files.items()}
    made = sum(map(len, mutants.values()))
    if not made:
        return Mutation(
            chosen.since, len(chosen.files), budget, 0.0, 0, Counter(), (), (), 0, (), ()
        )
    try:
        with _stops_on_termination(), copied(root) as copy:
            return _run(copy, chosen, mutants, command, budget, say)
    except KeyboardInterrupt:
        return Mutation(
            chosen.since,
            len(chosen.files),
            budget,
            0.0,
            made,
            Counter(),
            (),
            (),
            made,
            (),
            (),
            interrupted=True,
        )


def _run(
    copy: Copy,
    chosen: Targets,
    mutants: Mapping[str, list[Mutant]],
    command: Sequence[str],
    budget: float,
    say: Callable[[str], None],
) -> Mutation:
    suites, untested = _suites(copy, [p for p, found in mutants.items() if found], command)
    for suite, files in suites:
        say(f"Running the {suite.name} without a break")
        suite.prepare([m for path in files for m in mutants[path]])
    by_path = {path: suite for suite, files in suites for path in files}
    queue = by_turns(m for path in by_path for m in mutants[path])
    reached = [m for m in queue if by_path[m.path].tests(m) != ()]
    unreached = tuple(m for m in queue if by_path[m.path].tests(m) == ())
    say(f"Trying {len(reached)} break{'' if len(reached) == 1 else 's'} for up to {budget:g}s")
    started = time.monotonic()
    outcomes, survivors, interrupted = _try(copy, by_path, reached, started + budget)
    seconds = time.monotonic() - started
    unstable = () if interrupted else tuple(t for s, _ in suites for t in s.recheck())

    return Mutation(
        chosen.since,
        len(chosen.files),
        budget,
        seconds,
        sum(len(mutants[p]) for p in by_path),
        outcomes,
        tuple(sorted(survivors, key=lambda s: (s.mutant.path, s.mutant.line, s.mutant.start))),
        tuple(sorted(unreached, key=lambda m: (m.path, m.line))),
        len(reached) - outcomes.total(),
        untested,
        unstable,
        interrupted,
    )


def _breaks(root: Path, path: str, lines: frozenset[int] | None) -> list[Mutant]:
    try:
        source = (root / path).read_bytes()
    except OSError:
        return []
    language = for_path(path)
    if language is None:
        return python.mutants(path, source, lines)
    return scanned.mutants(path, source, language, lines)


def _language(path: str) -> str:
    language = for_path(path)
    return "Python" if language is None else language.name


def _suites(
    copy: Copy, paths: Sequence[str], command: Sequence[str]
) -> tuple[list[tuple[Suite, list[str]]], tuple[str, ...]]:
    """The test runner for each file: the closest project of its language around it, or the
    user's command for the files of the language it tests."""
    if command:
        found = [_asked(command)]
    else:
        try:
            found = runners.suites(copy.root, [copy.root])
        except runners.ProjectError as error:
            raise MutateError(str(error).replace(str(copy.root), "the project")) from None
    grouped: dict[runners.Suite, list[str]] = defaultdict(list)
    untested = []
    for path in paths:
        around = [
            s
            for s in found
            if s.runner in _RUNNERS[_language(path)]
            and (s.directory == "." or PurePosixPath(path).is_relative_to(s.directory))
        ]
        if around:
            grouped[max(around, key=lambda s: len(PurePosixPath(s.directory).parts))].append(path)
        else:
            untested.append(path)
    return [(_suite(copy, s, found, bool(command)), files) for s, files in grouped.items()], tuple(
        untested
    )


def _asked(command: Sequence[str]) -> runners.Suite:
    names = [Path(word).name for word in command]
    for name in ("pytest", "go", "cargo", "bun"):
        if name in names:
            return runners.Suite(name, ".", tuple(command))
    return runners.Suite("vitest", ".", tuple(command))


def _suite(copy: Copy, suite: runners.Suite, found: Sequence[runners.Suite], asked: bool) -> Suite:
    place = "" if suite.directory == "." else f" in {suite.directory}"
    name = f"{suite.runner} tests{place}"
    directory = copy.root / suite.directory
    if suite.runner != "pytest":
        reach = None if asked else Reach(copy.root, tuple(found))
        lines = None if reach is None else partial(reach.line_in, suite)
        return WholeSuite(suite.runner, name, suite.command, directory, lines)
    words = [Path(word).name for word in suite.command]
    arguments = suite.command[words.index("pytest") + 1 :] if asked else ()
    return PytestSuite(copy, name, directory, arguments)


def _try(
    copy: Copy, suites: dict[str, Suite], mutants: Sequence[Mutant], deadline: float
) -> tuple[Counter[Outcome], list[Survivor], bool]:
    outcomes: Counter[Outcome] = Counter()
    survivors = []
    for mutant in mutants:
        if time.monotonic() >= deadline:
            break
        suite = suites[mutant.path]
        try:
            with _broken(copy.root / mutant.path, mutant):
                outcome = suite.attempt(mutant)
        except KeyboardInterrupt:
            return outcomes, survivors, True
        outcomes[outcome] += 1
        if outcome == "survived":
            tests = suite.tests(mutant)
            survivors.append(Survivor(mutant, (f"all {suite.name}",) if tests is None else tests))
    return outcomes, survivors, False


@contextlib.contextmanager
def _broken(file: Path, mutant: Mutant) -> Generator[None, None, None]:
    """`file`, which is in the copy, with the break in it. Its compiled form goes too, because
    Python would trust one with the same size written in the same second."""
    source = file.read_bytes()
    for cached in (file.parent / "__pycache__").glob(f"{file.stem}.*.pyc"):
        cached.unlink()
    file.write_bytes(mutant.apply(source))
    try:
        yield
    finally:
        file.write_bytes(source)


@contextlib.contextmanager
def _stops_on_termination() -> Generator[None, None, None]:
    """Let SIGTERM, which an agent's tool sends when it gives up, stop the tests and delete the
    copy as Ctrl-C does."""
    if threading.current_thread() is not threading.main_thread() or os.name != "posix":
        yield
        return

    def interrupt(number: int, frame: FrameType | None) -> None:
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGTERM, interrupt)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)


def progress(line: str) -> None:
    print(line, file=sys.stderr, flush=True)
