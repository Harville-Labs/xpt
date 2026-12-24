"""Which of the repository's changed files matter to one project, and as what.

A changed file is the project's own source, which its import graph covers, or a file that no
graph covers. The second kind, such as a fixture, a lockfile, or configuration, runs all of the
project's tests when it is in the project or in a directory above it. A file that belongs to
another project stands for the sources here that can reach it at run time.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from xpt.reach.model import Project
from xpt.reach.text import BY_RUNNER, Sources
from xpt.runners import Suite

_TOOLS = frozenset({".cargo", ".config"})
_PROSE = frozenset({".md", ".rst", ".txt"})
"""Files no tool reads as configuration for a directory below them."""


@dataclass(frozen=True, slots=True)
class Split:
    """`changed` holds the changed source files. `reasons` maps them, and the files that may
    reach a change at run time, to why a test that uses the file is chosen. `everything` is why
    all tests have to run."""

    changed: frozenset[str] = frozenset()
    reasons: Mapping[str, str] = field(default_factory=dict)
    everything: str | None = None


def split(project: Project, sources: Sources, paths: Iterable[str]) -> Split:
    changed: set[str] = set()
    reasons: dict[str, str] = {}
    seen = [p for p in paths if _visible(p)]
    for path in seen:
        if is_own(project, path):
            changed.add(path)
            reasons[path] = f"reaches {path}, which changed"
            continue
        if _covers(project, path):
            return Split(everything=f"{path} changed, and no import shows which tests read it")
        outside = not _inside(path, project.suite.directory)
        if named := sources.configured(_first_apart(project, path), outside=outside):
            return Split(everything=f"{path} changed, and {named} names its directory")
    for path in seen:
        names = {PurePosixPath(path).name}
        if not _inside(path, project.suite.directory) or not is_own(project, path):
            names.add(_first_apart(project, path))
        for reader, name in sources.naming(sorted(names)):
            reasons.setdefault(reader, f"reaches {reader}, which names {name}")
    if seen:
        for path, how in sources.always.items():
            reasons.setdefault(path, f"reaches {path}, which {how}")
    return Split(frozenset(changed), reasons)


def owner(suites: Iterable[Suite], path: str) -> str | None:
    """The deepest project directory that holds `path`."""
    holding = [s.directory for s in suites if _inside(path, s.directory)]
    return max(holding, key=lambda d: 0 if d == "." else len(d), default=None)


def _inside(path: str, directory: str) -> bool:
    return directory == "." or PurePosixPath(path).is_relative_to(directory)


def _visible(path: str) -> bool:
    hidden = (p for p in PurePosixPath(path).parts[:-1] if p.startswith("."))
    return all(p in _TOOLS for p in hidden)


def is_own(project: Project, path: str) -> bool:
    """Whether the project's import graph decides about `path`. Only pytest's map is limited to
    the project's directory."""
    runner = project.suite.runner
    return PurePosixPath(path).suffix in BY_RUNNER[runner].extensions and (
        runner != "pytest" or _inside(path, project.suite.directory)
    )


def _covers(project: Project, path: str) -> bool:
    """Whether a file no import covers belongs to the project or sits above it, where a tool
    looks for its configuration."""
    holder = owner(project.suites, path)
    mine = project.suite.directory
    if _belongs_to_another_language(project, path):
        return False
    if holder != mine and PurePosixPath(path).suffix in _PROSE:
        return False
    return holder == mine or _inside(f"{mine}/x", str(PurePosixPath(path).parent))


def _belongs_to_another_language(project: Project, path: str) -> bool:
    suffix = PurePosixPath(path).suffix
    return any(
        suffix in BY_RUNNER[s.runner].extensions and _inside(path, s.directory)
        for s in project.suites
        if s.runner != project.suite.runner and s.runner in BY_RUNNER
    )


def _first_apart(project: Project, path: str) -> str:
    """The first directory or file in `path` that the project's own path doesn't share."""
    mine = () if project.suite.directory == "." else PurePosixPath(project.suite.directory).parts
    parts = PurePosixPath(path).parts
    shared = next(
        (n for n, (a, b) in enumerate(zip(mine, parts, strict=False)) if a != b),
        min(len(mine), len(parts) - 1),
    )
    return parts[shared]
