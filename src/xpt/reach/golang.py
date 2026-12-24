"""The packages of a Go module whose tests can reach a file, from `go list`. The graph is read
from the source as it is now, so it needs no recording and can't be out of date."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from xpt.reach.model import Project, ReachError
from xpt.reach.split import Split
from xpt.reach.tool import relative, run, strings
from xpt.record import json_object
from xpt.runners import Suite

_FIELDS = (
    "ImportPath,Dir,Deps,Imports,TestImports,XTestImports,TestGoFiles,XTestGoFiles,Standard,Error"
)


@dataclass(frozen=True, slots=True)
class _Package:
    path: str
    directory: str | None
    deps: tuple[str, ...]
    imports: tuple[str, ...]
    test_imports: tuple[str, ...]
    has_tests: bool
    standard: bool
    broken: bool


@dataclass(frozen=True)
class Graph:
    project: Project
    packages: Mapping[str, _Package]

    @classmethod
    def read(cls, project: Project) -> Graph:
        out = run(
            ["go", "list", "-e", "-test", "-deps", f"-json={_FIELDS}", "./..."], project.directory
        )
        packages = {p.path: p for p in _parse(out, project.root)}
        return cls(project, packages)

    def select(self, split: Split) -> dict[str, str]:
        by_directory = {p.directory: p.path for p in self._own() if p.directory is not None}
        reached: dict[str, str] = {}
        only: dict[str, str] = {}
        for path, reason in split.reasons.items():
            package = by_directory.get(str(PurePosixPath(path).parent))
            if package is not None:
                (only if path.endswith("_test.go") else reached).setdefault(package, reason)
            elif path in split.changed and PurePosixPath(path).is_relative_to(
                self.project.suite.directory
            ):
                raise ReachError(f"{path} changed, and it is in no package of the module")
        found = {}
        for package in self._tested():
            tested = self.packages.get(f"{package.path}.test")
            deps = (package.path, *(tested.deps if tested is not None else package.deps))
            why = only.get(package.path) or next((reached[d] for d in deps if d in reached), None)
            if why is None and (package.broken or tested is None):
                why = "does not build"
            if why is None and (helper := self._starts_processes(package)):
                why = f"its tests use {helper}, which starts processes"
            if why is not None:
                found[self._argument(package)] = why
        return found

    def commands(self, tests: Mapping[str, str]) -> tuple[Suite, ...]:
        """`-count=1` keeps Go from answering from its cache, which doesn't see what a program
        that a test starts was built from."""
        suite = self.project.suite
        return (replace(suite, command=(*suite.command[:-1], "-count=1", *sorted(tests))),)

    def _own(self) -> Iterator[_Package]:
        """The packages as written, without the copies and the program built for each test."""
        built = {f"{path}.test" for path in self.packages}
        return (
            p
            for p in self.packages.values()
            if not p.standard and " " not in p.path and p.path not in built
        )

    def _tested(self) -> Iterator[_Package]:
        base = PurePosixPath(self.project.suite.directory)
        for p in self._own():
            if p.has_tests and p.directory is not None:
                if PurePosixPath(p.directory).is_relative_to(base):
                    yield p

    def _starts_processes(self, package: _Package) -> str | None:
        """A package from outside the repository that the tests import and that runs programs."""
        for name in package.test_imports:
            helper = self.packages.get(name)
            if helper is None or helper.standard or helper.directory is not None:
                continue
            closure = (helper, *(self.packages[d] for d in helper.deps if d in self.packages))
            if any(not p.standard and "os/exec" in p.imports for p in closure):
                return name
        return None

    def _argument(self, package: _Package) -> str:
        inside = PurePosixPath(package.directory or ".").relative_to(self.project.suite.directory)
        return "." if str(inside) == "." else f"./{inside}"


def _parse(out: str, root: Path) -> Iterator[_Package]:
    decoder, at = json.JSONDecoder(), 0
    try:
        while at < len(out.rstrip()):
            data, end = decoder.raw_decode(out, at)
            at = end + len(out[end:]) - len(out[end:].lstrip())
            yield _package(json_object(data, "package"), root)
    except ValueError as error:
        raise ReachError(f"go list printed something xpt can't read: {error}") from None


def _package(data: dict[str, object], root: Path) -> _Package:
    test_imports = {*strings(data.get("TestImports")), *strings(data.get("XTestImports"))}
    return _Package(
        str(data.get("ImportPath")),
        relative(root, str(data.get("Dir", ""))),
        tuple(d.split(" ", 1)[0] for d in strings(data.get("Deps"))),
        tuple(strings(data.get("Imports"))),
        tuple(sorted(test_imports)),
        bool(data.get("TestGoFiles") or data.get("XTestGoFiles")),
        bool(data.get("Standard")),
        "Error" in data,
    )
