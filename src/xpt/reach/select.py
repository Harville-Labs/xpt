"""The tests of every project in a repository that a change, or one line, can reach.

`Reach(root)` finds the projects as `xpt test` does and reads each one's dependency graph once.
`changed(since)` answers for `git diff`, and `line(path, line)` for one line of the source as it
is now, which is what `xpt mutate` asks before it breaks that line.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Protocol

from xpt import affected, changes, runners
from xpt.affected import Pick
from xpt.reach import cargo, golang, text, typescript
from xpt.reach.model import Level, Project, ReachError, Selection, every
from xpt.reach.split import Split, is_own, split
from xpt.reach.text import BY_RUNNER, Sources
from xpt.runners import Suite

LEVELS: Mapping[str, Level] = {
    "pytest": "test",
    "vitest": "file",
    "bun": "file",
    "go": "package",
    "cargo": "target",
}


class _Graph(Protocol):
    def select(self, split: Split) -> dict[str, str]: ...

    def commands(self, tests: Mapping[str, str]) -> tuple[Suite, ...]: ...


_GRAPHS: Mapping[str, Callable[[Project, Sources], _Graph]] = {
    "vitest": typescript.Graph.read,
    "bun": typescript.Graph.read,
    "go": lambda project, sources: golang.Graph.read(project),
    "cargo": lambda project, sources: cargo.Graph.read(project),
}


@dataclass
class Reach:
    root: Path
    suites: tuple[Suite, ...]
    _sources: dict[Suite, Sources] = field(default_factory=dict)
    _graphs: dict[Suite, _Graph | ReachError] = field(default_factory=dict)

    @classmethod
    def of(cls, root: Path, under: Iterable[Path] | None = None) -> Reach:
        """Every project of the repository, or those in the directories `under`. Raises
        runners.ProjectError when there is none."""
        root = root.resolve()
        return cls(root, tuple(runners.suites(root, under or [root])))

    @property
    def only_pytest(self) -> bool:
        """Whether one pytest project at the root is all there is, so its map alone answers."""
        return [(s.runner, s.directory) for s in self.suites] == [("pytest", ".")]

    def changed(self, since: str | None = None) -> tuple[Selection, ...]:
        """The tests that can fail because of the changes since `since`, for each project. The
        default is the branch's base, and for pytest the commit its map was built at."""
        try:
            label = changes.label(self.root, since)
            paths = changes.paths(self.root, since)
            outside = changes.outside(self.root, since)
        except changes.GitError as error:
            return tuple(every(s, LEVELS[s.runner], str(error)) for s in self.suites)
        if outside:
            reason = (
                f"{outside[0]} changed outside this directory; run xpt from the repository root"
            )
            return tuple(every(s, LEVELS[s.runner], reason, label) for s in self.suites)
        return tuple(
            self._pytest(s, since) if s.runner == "pytest" else self._graphed(s, paths, label)
            for s in self.suites
        )

    def line(self, path: str, line: int) -> tuple[Selection, ...]:
        """The tests that can run `line` of `path`, a file relative to the root that has not
        changed since pytest's map was built."""
        return tuple(self.line_in(s, path, line) for s in self.suites)

    def line_in(self, suite: Suite, path: str, line: int) -> Selection:
        """What `line` returns for one project."""
        if suite.runner == "pytest":
            return self._pytest_line(suite, path, line)
        return self._graphed(suite, [path], None)

    def _graphed(self, suite: Suite, paths: Iterable[str], since: str | None) -> Selection:
        level = LEVELS[suite.runner]
        project = Project(self.root, suite, self.suites)
        found = split(project, self._read(suite), paths)
        if found.everything is not None:
            return every(suite, level, found.everything, since)
        if not found.reasons:
            return Selection(suite, level, since=since)
        try:
            graph = self._graph(project)
            tests = graph.select(found)
        except ReachError as error:
            return every(suite, level, str(error), since)
        picks = tuple(Pick(t, reason) for t, reason in sorted(tests.items()))
        return Selection(
            suite, level, picks, commands=graph.commands(tests) if tests else (), since=since
        )

    def _pytest(self, suite: Suite, since: str | None) -> Selection:
        project = Project(self.root, suite, self.suites)

        def elsewhere(base: str) -> affected.Elsewhere:
            others = [p for p in changes.paths(self.root, base) if not is_own(project, p)]
            return self._elsewhere(project, others)

        return _of_pytest(suite, affected.affected(project.directory, since, elsewhere))

    def _pytest_line(self, suite: Suite, path: str, line: int) -> Selection:
        project = Project(self.root, suite, self.suites)
        if is_own(project, path):
            return _of_pytest(
                suite, affected.reaching(project.directory, _within(path, suite), line)
            )
        others = self._elsewhere(project, [path])
        if others.everything is not None:
            return every(suite, "test", others.everything)
        return _of_pytest(suite, affected.running(project.directory, others.reaching))

    def _elsewhere(self, project: Project, paths: Iterable[str]) -> affected.Elsewhere:
        found = split(project, self._read(project.suite), paths)
        reaching = {_within(p, project.suite): r for p, r in found.reasons.items()}
        return affected.Elsewhere(found.everything, reaching)

    def _read(self, suite: Suite) -> Sources:
        if suite not in self._sources:
            directory = self.root / suite.directory
            self._sources[suite] = text.read(self.root, directory, BY_RUNNER[suite.runner])
        return self._sources[suite]

    def _graph(self, project: Project) -> _Graph:
        suite = project.suite
        if suite not in self._graphs:
            try:
                self._graphs[suite] = _GRAPHS[suite.runner](project, self._read(suite))
            except ReachError as error:
                self._graphs[suite] = error
        found = self._graphs[suite]
        if isinstance(found, ReachError):
            raise found
        return found


def _within(path: str, suite: Suite) -> str:
    return PurePosixPath(path).relative_to(suite.directory).as_posix()


def _of_pytest(suite: Suite, result: affected.Affected) -> Selection:
    if result.everything is not None:
        return every(suite, "test", result.everything, result.since)
    tests = [p.test for p in result.tests]
    commands = (replace(suite, command=(*suite.command, *tests)),) if tests else ()
    return Selection(suite, "test", result.tests, commands=commands, since=result.since)
