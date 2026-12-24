"""The Cargo packages and test targets whose tests can reach a file, from `cargo metadata`. A
file in `tests/` reaches only its own package's test targets."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from xpt.reach.model import Project, ReachError
from xpt.reach.split import Split
from xpt.reach.tool import relative, run
from xpt.record import json_object
from xpt.runners import Suite

_OWN_ONLY = frozenset({"tests", "examples", "benches"})


@dataclass(frozen=True, slots=True)
class _Dependency:
    name: str
    directory: str | None
    dev: bool


@dataclass(frozen=True, slots=True)
class _Package:
    name: str
    directory: str
    dependencies: tuple[_Dependency, ...]
    tests: Mapping[str, str]
    """The name of each `tests/` target by its source file."""


@dataclass(frozen=True)
class Graph:
    project: Project
    members: frozenset[str]
    packages: Mapping[str, _Package]

    @classmethod
    def read(cls, project: Project) -> Graph:
        found: dict[str, _Package] = {}
        members = {p.directory: p for p in _metadata(project.root, project.directory)}
        waiting = list(members.values())
        while waiting:
            package = waiting.pop()
            if package.directory in found:
                continue
            found[package.directory] = package
            for d in package.dependencies:
                if d.directory is not None and d.directory not in found:
                    waiting += [
                        p
                        for p in _metadata(project.root, project.root / d.directory)
                        if p.directory == d.directory
                    ]
        return cls(project, frozenset(members), found)

    def select(self, split: Split) -> dict[str, str]:
        reached: dict[str, str] = {}
        found: dict[str, str] = {}
        for path, reason in split.reasons.items():
            package = self._package(path)
            if package is None:
                if path in split.changed and _inside(path, self.project.suite.directory):
                    raise ReachError(f"{path} changed, and it is in no package of the workspace")
                continue
            part = PurePosixPath(path).relative_to(package.directory).parts[0]
            if part not in _OWN_ONLY:
                reached.setdefault(package.directory, reason)
            elif package.directory in self.members:
                target = package.tests.get(path)
                name = f"{package.name}/{target}" if target else package.name
                found.setdefault(name, reason)
        for directory in sorted(self.members):
            for near in self._closure(self.packages[directory]):
                if near in reached:
                    found[self.packages[directory].name] = reached[near]
                    break
        return {t: r for t, r in found.items() if "/" not in t or t.split("/")[0] not in found}

    def commands(self, tests: Mapping[str, str]) -> tuple[Suite, ...]:
        suite = self.project.suite
        base = [a for a in suite.command if a != "--workspace"]
        targets: dict[str, list[str]] = {}
        for test in sorted(tests):
            package, _, target = test.partition("/")
            targets.setdefault(package, []).extend([target] if target else [])
        whole = [a for p, names in targets.items() if not names for a in ("-p", p)]
        found = [replace(suite, command=(*base, *whole))] if whole else []
        for package, names in targets.items():
            if names:
                chosen = [a for n in names for a in ("--test", n)]
                found.append(replace(suite, command=(*base, "-p", package, *chosen)))
        return tuple(found)

    def _package(self, path: str) -> _Package | None:
        holding = [p for p in self.packages.values() if _inside(path, p.directory)]
        return max(holding, key=lambda p: len(PurePosixPath(p.directory).parts), default=None)

    def _closure(self, package: _Package) -> Iterator[str]:
        """The package and every local one it is built from, with only its own dev-dependencies."""
        seen: set[str] = set()
        waiting = [package.directory, *self._local(package, dev=True)]
        while waiting:
            directory = waiting.pop(0)
            if directory not in seen:
                seen.add(directory)
                yield directory
                waiting += self._local(self.packages[directory], dev=False)

    def _local(self, package: _Package, *, dev: bool) -> list[str]:
        """The directories of the package's local dependencies. One without a path matches by
        name, because `[patch]` can point it at a package of the repository."""
        wanted = [d for d in package.dependencies if dev or not d.dev]
        directories = {d.directory for d in wanted}
        names = {d.name for d in wanted}
        return [
            p.directory
            for p in self.packages.values()
            if p.directory in directories or p.name in names
        ]


def _inside(path: str, directory: str) -> bool:
    return PurePosixPath(path).is_relative_to(directory)


def _metadata(root: Path, directory: Path) -> list[_Package]:
    out = run(["cargo", "metadata", "--no-deps", "--format-version", "1"], directory)
    try:
        packages = json_object(json.loads(out), "metadata").get("packages")
        if not isinstance(packages, list):
            raise ValueError("it lists no packages")
        read = [_read(root, json_object(p, "package")) for p in packages]
    except ValueError as error:
        raise ReachError(f"cargo metadata printed something xpt can't read: {error}") from None
    return [p for p in read if p is not None]


def _read(root: Path, data: dict[str, object]) -> _Package | None:
    directory = relative(root, str(Path(str(data.get("manifest_path"))).parent))
    if directory is None:
        return None
    dependencies = [json_object(d, "dependency") for d in _list(data.get("dependencies"))]
    targets = [json_object(t, "target") for t in _list(data.get("targets"))]
    tests = {
        source: str(t.get("name"))
        for t in targets
        if t.get("kind") == ["test"]
        and (source := relative(root, str(t.get("src_path")))) is not None
    }
    return _Package(
        str(data.get("name")),
        directory,
        tuple(
            _Dependency(
                str(d.get("name")), relative(root, str(d.get("path") or "")), d.get("kind") == "dev"
            )
            for d in dependencies
        ),
        tests,
    )


def _list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []
