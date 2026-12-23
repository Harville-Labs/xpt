"""`xpt test`: run every project's own test runner and gather their failed expect() calls.

Each language's library sees XPT_RUN_DIR, records a failed call there, and lets the test run
on, so a runner exits 0 when only expect() calls failed. xpt then reports those calls and
fails the run itself. A runner that fails for another reason has its own output shown.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from xpt import render
from xpt.group import Group
from xpt.languages.table import for_path
from xpt.record import RUN_DIRECTORY, Recorder, new_run_id, state_directory
from xpt.sources import searched
from xpt.value import Json

MANIFESTS = ("pyproject.toml", "pytest.ini", "package.json", "go.mod", "Cargo.toml")
MAX_LINES = 200
_NOT_PROJECTS = frozenset({"target", "vendor", "testdata", "fixtures", "dist", "build"})
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass(frozen=True, slots=True)
class Suite:
    """One runner to start in `directory`, a path relative to the root."""

    runner: str
    directory: str
    command: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Ran:
    """How a suite ended. `code` is None when its command could not start."""

    suite: Suite
    code: int | None
    seconds: float
    output: str


def suites(root: Path) -> list[Suite]:
    """Every project under `root`, pytest first so that its report covers only its own run."""
    found: list[Suite] = []
    for directory in _directories(root):
        for detect in (_pytest, _javascript, _go, _cargo):
            found.extend(
                Suite(runner, directory.relative_to(root).as_posix(), command)
                for runner, command in detect(root, directory)
            )
    return sorted(_outermost(root, found), key=lambda s: s.runner != "pytest")


Detected = Iterator[tuple[str, tuple[str, ...]]]


def _directories(root: Path) -> Iterator[Path]:
    for name, dirs, files in os.walk(root):
        directory = Path(name)
        dirs[:] = sorted(d for d in dirs if d not in _NOT_PROJECTS and searched(directory / d))
        if any(m in files for m in MANIFESTS):
            yield directory


def _outermost(root: Path, found: Iterable[Suite]) -> Iterator[Suite]:
    """Leave out a project that the runner of one above it already covers: a Cargo workspace
    member, and a pytest project without a lockfile of its own."""
    above: list[Suite] = []
    for suite in found:
        directory = root / suite.directory
        covered = any(
            a.runner == suite.runner
            and directory != root / a.directory
            and directory.is_relative_to(root / a.directory)
            and (
                suite.runner != "cargo" or "[workspace" in _text(root / a.directory / "Cargo.toml")
            )
            for a in above
        )
        locked = suite.runner == "pytest" and (directory / "uv.lock").is_file()
        if suite.runner in ("pytest", "cargo") and covered and not locked:
            continue
        above.append(suite)
        yield suite


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _pytest(root: Path, directory: Path) -> Detected:
    if not (directory / "pytest.ini").is_file() and "pytest" not in _text(
        directory / "pyproject.toml"
    ):
        return
    locked = any((d / "uv.lock").is_file() for d in _up_to(root, directory))
    if locked and shutil.which("uv"):
        yield "pytest", ("uv", "run", "pytest")
    else:
        yield "pytest", (sys.executable, "-m", "pytest")


def _javascript(root: Path, directory: Path) -> Detected:
    try:
        package = json.loads(_text(directory / "package.json") or "{}")
    except json.JSONDecodeError:
        return
    if not isinstance(package, dict):
        return
    sections = [package.get(k) for k in ("scripts", "dependencies", "devDependencies")]
    scripts, *dependencies = [s if isinstance(s, dict) else {} for s in sections]
    commands = " ".join(str(s) for s in scripts.values())
    if "vitest" in commands or any("vitest" in d for d in dependencies):
        local = (d / "node_modules" / ".bin" / "vitest" for d in _up_to(root, directory))
        binary = next(
            (shutil.which(p.name, path=p.parent) for p in local if p.parent.is_dir()), None
        )
        yield "vitest", (binary or "vitest", "run")
    if re.search(r"\bbun test\b", commands):
        yield "bun", ("bun", "test")


def _go(root: Path, directory: Path) -> Detected:
    if (directory / "go.mod").is_file():
        yield "go", ("go", "test", "./...")


def _cargo(root: Path, directory: Path) -> Detected:
    if (directory / "Cargo.toml").is_file():
        yield "cargo", ("cargo", "test", "--quiet", "--workspace", "--no-fail-fast")


def _up_to(root: Path, directory: Path) -> list[Path]:
    """`directory` and those above it, up to `root`."""
    return [d for d in (directory, *directory.parents) if d.is_relative_to(root)]


def run(
    root: Path, chosen: Sequence[Suite], started: Callable[[Suite], None]
) -> tuple[str, list[Ran]]:
    """Run each suite in turn, all recording to one new run, and make it the latest."""
    recorder = Recorder(root, new_run_id(), "main", enabled=True, managed=True)
    run_dir = state_directory(root) / "runs" / recorder.run
    run_dir.mkdir(parents=True)
    done = []
    for suite in chosen:
        started(suite)
        done.append(_run(root, suite, run_dir))
    recorder.finish(source=True)
    return recorder.run, done


def _run(root: Path, suite: Suite, run_dir: Path) -> Ran:
    env = {**os.environ, RUN_DIRECTORY: str(run_dir), "NO_COLOR": "1", "PYTHONIOENCODING": "utf-8"}
    start = time.monotonic()
    try:
        done = subprocess.run(
            suite.command,
            cwd=root / suite.directory,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        reason = f"{suite.command[0]} could not start: {error.strerror or error}. Is it installed?"
        return Ran(suite, None, 0.0, reason)
    return Ran(suite, done.returncode, time.monotonic() - start, _ANSI.sub("", done.stdout))


_LANGUAGE = {
    "pytest": "Python",
    "vitest": "TypeScript",
    "bun": "TypeScript",
    "go": "Go",
    "cargo": "Rust",
}
_NO_TESTS = {"pytest": 5}


def passed(ran: Ran) -> bool:
    return ran.code == 0 or (ran.code is not None and _NO_TESTS.get(ran.suite.runner) == ran.code)


def reported(groups: Iterable[Group]) -> list[Group]:
    """The groups xpt has to show. pytest's own output already holds the Python ones."""
    return [g for g in groups if for_path(g.site.path) is not None]


def lines(run: str, done: Sequence[Ran], groups: Sequence[Group]) -> list[str]:
    shown: list[str] = []
    for ran in done:
        if not passed(ran):
            shown += [f"--- {_name(ran.suite)}: {_shown(ran.suite)}", *_tail(ran.output)]
    if own := reported(groups):
        shown += render.failures_lines(run, own, "")
    return [*shown, *(f"{_name(r.suite)}: {_result(r, groups)}" for r in done)]


def _name(suite: Suite) -> str:
    return suite.runner if suite.directory == "." else f"{suite.runner} {suite.directory}"


def _shown(suite: Suite) -> str:
    program, *arguments = suite.command
    return " ".join([Path(program).name, *arguments])


def _result(ran: Ran, groups: Iterable[Group]) -> str:
    if ran.code is None:
        return "did not start"
    took = f"in {ran.seconds:.1f}s"
    if not passed(ran):
        return f"failed {took}, exit code {ran.code}"
    failed = sum(_ran_by(ran.suite, g) for g in groups)
    if failed:
        return f"failed {took}, {failed} expect() call{'' if failed == 1 else 's'}"
    return f"passed {took}" if ran.code == 0 else "has no tests"


def _ran_by(suite: Suite, group: Group) -> bool:
    language = for_path(group.site.path)
    name = "Python" if language is None else language.name
    if _LANGUAGE.get(suite.runner, name) != name:
        return False
    return suite.directory == "." or group.site.path.startswith(f"{suite.directory}/")


def _tail(output: str) -> list[str]:
    """The end of a failed runner's output, where runners put their summary."""
    found = output.strip().splitlines()
    hidden = len(found) - MAX_LINES
    return found if hidden <= 0 else [f"... {hidden} lines left out", *found[-MAX_LINES:]]


def to_json(ran: Ran) -> dict[str, Json]:
    return {
        "runner": ran.suite.runner,
        "directory": ran.suite.directory,
        "command": list(ran.suite.command),
        "code": ran.code,
        "seconds": round(ran.seconds, 3),
        "output": "" if passed(ran) else ran.output,
    }
