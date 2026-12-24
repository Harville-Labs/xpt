"""Which lines of which files `xpt mutate` breaks."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from xpt import changes, sources
from xpt.affected import TEST_FILES
from xpt.changes import GitError
from xpt.languages.table import LANGUAGES
from xpt.mutation.mutant import MutateError

PATTERNS = ("*.py", *sorted(f"*{e}" for language in LANGUAGES for e in language.extensions))
_NOT_THE_CODE = (
    *TEST_FILES,
    "conftest.py",
    "setup.py",
    "*_test.go",
    "*.test.*",
    "*.spec.*",
    "*.config.*",
    "*.d.ts",
    "build.rs",
)
_TEST_DIRECTORIES = frozenset({"test", "tests", "__tests__", "testdata", "benches", "examples"})
_LINES = re.compile(r"(.+?):(\d+)(?:-(\d+))?")

Lines = frozenset[int] | None
"""The lines to break, None for every line."""


@dataclass(frozen=True, slots=True)
class Targets:
    """`since` is the ref the changed lines are against, None when no diff was needed."""

    since: str | None
    files: Mapping[str, Lines]


@dataclass(frozen=True, slots=True)
class _Asked:
    path: str
    lines: Lines

    def covers(self, path: str) -> bool:
        return self.path == "." or path == self.path or path.startswith(f"{self.path}/")


def targets(root: Path, paths: Iterable[str], since: str | None, everything: bool) -> Targets:
    """The changed lines, narrowed to `paths`. A path with line numbers, as in `a.py:12-20`,
    names its lines whether or not they changed, and `everything` names every line."""
    asked = [_asked(root, p) for p in paths]
    exact = [a for a in asked if a.lines is not None]
    broad = [a for a in asked if a.lines is None]
    label = None
    found: dict[str, Lines] = {}
    try:
        if everything:
            found = dict.fromkeys(changes.files(root, PATTERNS))
        elif broad or not asked:
            diff = changes.changes(root, since, PATTERNS)
            label = diff.since
            for h in diff.hunks:
                found[h.path] = (found.get(h.path) or frozenset()) | frozenset(h.lines)
    except GitError as error:
        raise MutateError(
            f"xpt mutate finds the changed lines and the project's files with git, and {error}. "
            "Run it inside a git repository with git installed."
        ) from None
    kept = {
        path: lines
        for path, lines in found.items()
        if _is_code(root, path) and (not asked or any(a.covers(path) for a in broad))
    }
    for a in exact:
        kept[a.path] = (kept.get(a.path) or frozenset()) | (a.lines or frozenset())
    return Targets(label, dict(sorted(kept.items())))


def _asked(root: Path, text: str) -> _Asked:
    lines: Lines = None
    name = text
    if not (root / text).exists() and (found := _LINES.fullmatch(text)):
        name = found[1]
        first = int(found[2])
        lines = frozenset(range(first, int(found[3] or first) + 1))
    path = (root / name).resolve()
    if not path.exists() or not path.is_relative_to(root):
        raise MutateError(f"{name} is not a file or directory in {root}.")
    if lines is not None and not path.is_file():
        raise MutateError(f"{name} is a directory, so it has no line numbers.")
    return _Asked(path.relative_to(root).as_posix(), lines)


def _is_code(root: Path, path: str) -> bool:
    """Whether `path` is the project's own code and not a test, a test's helper, a build
    file, or a file in a directory xpt never searches."""
    *directories, name = PurePosixPath(path).parts
    if any(fnmatch(name, pattern) for pattern in _NOT_THE_CODE):
        return False
    if _TEST_DIRECTORIES & set(directories):
        return False
    return all(
        sources.searched(root.joinpath(*directories[: n + 1])) for n in range(len(directories))
    )
