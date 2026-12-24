"""The Vitest and Bun test files that can reach a file, from the imports in the source. The
graph is read from the source as it is now, so it needs no recording and can't be out of date.

A test file with an import that can't be followed is always chosen, and a changed file that no
test file imports runs every test, because something else must load it.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from xpt import sources as project_sources
from xpt.reach import text
from xpt.reach.imports import Imports, Resolver
from xpt.reach.model import Project, ReachError
from xpt.reach.split import Split
from xpt.reach.text import SCRIPTS, Sources
from xpt.reach.tool import relative, run
from xpt.runners import Suite

_CONFIG = re.compile(r"(?:vite|vitest)(?:\.[\w-]+)?\.[cm]?[jt]s|bunfig\.toml")
_BUN_TEST = re.compile(r".+[._](?:test|spec)\.(?:[cm]?[jt]s|[jt]sx)")
_STRING = re.compile(r"[\"'`]([^\"'`\n$]+)[\"'`]")


@dataclass
class _Closure:
    files: set[str] = field(default_factory=set)
    packages: set[str] = field(default_factory=set)
    unknown: str | None = None

    def holds(self, path: str) -> bool:
        return path in self.files or any(
            p == "." or PurePosixPath(path).is_relative_to(p) for p in self.packages
        )


@dataclass
class Graph:
    project: Project
    sources: Sources
    tests: tuple[str, ...]
    configuration: tuple[str, ...]
    resolver: Resolver
    _imports: dict[str, Imports] = field(default_factory=dict)
    _closures: dict[str, _Closure] = field(default_factory=dict)

    @classmethod
    def read(cls, project: Project, sources: Sources) -> Graph:
        configuration = _configuration(project)
        aliased = "\n".join((project.root / c).read_text(encoding="utf-8") for c in configuration)
        tests = _vitest(project) if project.suite.runner == "vitest" else _bun(project)
        return cls(project, sources, tests, configuration, Resolver(project.root, aliased))

    def select(self, split: Split) -> dict[str, str]:
        setup = self._setup()
        inside = PurePosixPath(self.project.suite.directory)
        for path in split.changed:
            if setup.holds(path):
                raise ReachError(f"{path} changed, and the runner's configuration loads it")
            if "__mocks__" in PurePosixPath(path).parts:
                raise ReachError(f"{path} changed, and a mock can replace a module anywhere")
        found: dict[str, str] = {}
        reached: set[str] = set()
        for test in self.tests:
            closure = self._closure([test])
            for path, reason in split.reasons.items():
                if closure.holds(path):
                    reached.add(path)
                    found.setdefault(test, reason)
            if closure.unknown is not None:
                found.setdefault(test, closure.unknown)
        for path in split.changed - reached:
            if PurePosixPath(path).is_relative_to(inside):
                raise ReachError(f"{path} changed, and no test file imports it")
        return found

    def commands(self, tests: Mapping[str, str]) -> tuple[Suite, ...]:
        suite = self.project.suite
        base = self.project.suite.directory
        paths = [PurePosixPath(t).relative_to(base).as_posix() for t in sorted(tests)]
        prefix = "./" if suite.runner == "bun" else ""
        return (replace(suite, command=(*suite.command, *(f"{prefix}{p}" for p in paths))),)

    def _setup(self) -> _Closure:
        """What the runner loads for every test file: its configuration, the files that names,
        such as a setup file, and what they import."""
        named = set(self.configuration)
        for config in self.configuration:
            directory = (self.project.root / config).parent
            for name in _STRING.findall((self.project.root / config).read_text(encoding="utf-8")):
                path = Path(os.path.normpath(directory / name))
                if (
                    path.suffix in SCRIPTS
                    and path.is_file()
                    and path.is_relative_to(self.project.root)
                ):
                    named.add(path.relative_to(self.project.root).as_posix())
        return self._closure(sorted(named))

    def _closure(self, start: Iterable[str]) -> _Closure:
        found, waiting = _Closure(), list(start)
        while waiting:
            path = waiting.pop()
            if path in found.files:
                continue
            found.files.add(path)
            imports = self._of(path)
            waiting += imports.files
            if imports.unknown is not None and found.unknown is None:
                found.unknown = f"reaches {path}, which imports {imports.unknown}"
            for package in imports.packages - found.packages:
                found.packages.add(package)
                waiting += self._package(package)
        return found

    def _package(self, directory: str) -> list[str]:
        if directory == self.project.suite.directory:
            return list(self.sources.texts)
        found = text.read(self.project.root, self.project.root / directory, self.sources.escapes)
        return list(found.texts)

    def _of(self, path: str) -> Imports:
        if path not in self._imports:
            suffix = PurePosixPath(path).suffix
            if suffix not in self.sources.escapes.extensions:
                self._imports[path] = Imports(frozenset(), frozenset())
            else:
                content = self.sources.texts.get(path)
                if content is None:
                    content = (self.project.root / path).read_text(
                        encoding="utf-8", errors="replace"
                    )
                self._imports[path] = self.resolver.imports(path, content)
        return self._imports[path]


def _configuration(project: Project) -> tuple[str, ...]:
    found = []
    for current, dirs, files in os.walk(project.directory):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if project_sources.searched(here / d))
        found += [
            (here / f).relative_to(project.root).as_posix() for f in files if _CONFIG.fullmatch(f)
        ]
    return tuple(sorted(found))


def _vitest(project: Project) -> tuple[str, ...]:
    out = run([project.suite.command[0], "list", "--filesOnly", "--json"], project.directory)
    try:
        listed = json.loads(out[out.index("[") :])
        paths = {relative(project.root, str(entry["file"])) for entry in listed}
    except (ValueError, KeyError, TypeError) as error:
        raise ReachError(f"vitest list printed something xpt can't read: {error!r}") from None
    return tuple(sorted(p for p in paths if p is not None))


def _bun(project: Project) -> tuple[str, ...]:
    found = []
    for current, dirs, files in os.walk(project.directory):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if d != "node_modules")
        found += [
            (here / f).relative_to(project.root).as_posix() for f in files if _BUN_TEST.fullmatch(f)
        ]
    return tuple(sorted(found))
