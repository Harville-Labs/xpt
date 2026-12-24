"""Coverage of a TypeScript project, from the coverage package a Vitest project already has or
from `bun test`."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

from xpt.measure import lcov
from xpt.measure.model import Changed, Job, Lines, Measured, MeasureError, stream
from xpt.record import json_object

_PROVIDERS = ("v8", "istanbul")
_ADD = {
    "bun.lock": "bun add -d",
    "bun.lockb": "bun add -d",
    "pnpm-lock.yaml": "pnpm add -D",
    "yarn.lock": "yarn add -D",
}
_GLOB = re.compile(r"[\[\](){}*?!]")
_LIMITS = ("lines", "functions", "branches", "statements")


def vitest(job: Job) -> Measured:
    installed = [p for p in _PROVIDERS if _installed(job, f"@vitest/coverage-{p}")]
    if not installed:
        version = _version(job, "vitest")
        raise MeasureError(
            f"it needs @vitest/coverage-v8. Install it with {_adder(job)} "
            f"@vitest/coverage-v8{f'@{version}' if version else ''}"
        )
    options = [
        "--coverage.enabled",
        "--coverage.reporter=json",
        f"--coverage.reportsDirectory={job.scratch / 'vitest'}",
        "--coverage.reportOnFailure",
        *(f"--coverage.thresholds.{limit}=0" for limit in _LIMITS),
        *(f"--coverage.include={_pattern(job, f)}" for f in job.changed),
    ]
    if installed == ["istanbul"]:
        options.append("--coverage.provider=istanbul")
    code = stream([*job.suite.command, *options], job.directory)
    try:
        report = (job.scratch / "vitest" / "coverage-final.json").read_text(encoding="utf-8")
        files = json_object(json.loads(report), "coverage")
    except (OSError, ValueError):
        raise MeasureError(f"vitest exited {code} and wrote no coverage") from None
    counted = {Path(p).resolve(): json_object(f, "file") for p, f in files.items()}
    found = {}
    for f in job.changed:
        data = counted.get((job.root / f.path).resolve())
        if data is not None:
            found[f.path] = _lines(f, data)
    return Measured(code, found)


def bun(job: Job) -> Measured:
    options = ["--coverage", "--coverage-reporter=lcov", f"--coverage-dir={job.scratch}"]
    code = stream([*job.suite.command, *options], job.directory)
    try:
        report = (job.scratch / "lcov.info").read_text(encoding="utf-8")
    except OSError:
        raise MeasureError(f"bun test exited {code} and wrote no coverage") from None
    counted = lcov.read(report, job.root, job.directory)
    ignores = "coveragePathIgnorePatterns" in _text(job.directory / "bunfig.toml")
    found: dict[str, Lines] = {}
    for f in job.changed:
        if f.path in counted:
            lines = counted[f.path]
            found[f.path] = {n: ran for n, ran in lines.items() if n in f.outline.code}
        elif not ignores:
            found[f.path] = f.not_loaded()
    return Measured(code, found)


def _lines(file: Changed, data: Mapping[str, object]) -> Lines:
    """Each line takes the statements that start on it, or else the smallest one around it. A
    line directly in a function's body that starts no statement holds none, such as a type."""
    counts = json_object(data.get("s"), "s")
    statements = {k: _span(v) for k, v in json_object(data.get("statementMap"), "map").items()}
    functions = [
        _span(json_object(f, "function").get("loc"))
        for f in json_object(data.get("fnMap"), "functions").values()
    ]
    started: dict[int, bool] = {}
    painted: dict[int, bool | None] = {}
    spans = [(span, bool(counts.get(k))) for k, span in statements.items()]
    everything: list[tuple[tuple[int, int], bool | None]] = [
        *spans,
        *((s, None) for s in functions),
    ]
    for (start, end), ran in sorted(everything, key=lambda e: e[0][0] - e[0][1]):
        painted.update(dict.fromkeys(range(start, end + 1), ran))
    for (start, _), ran in spans:
        started[start] = started.get(start, False) or ran
    return {
        n: ran for n in file.outline.code if (ran := started.get(n, painted.get(n))) is not None
    }


def _span(value: object) -> tuple[int, int]:
    ends = json_object(value, "span")
    start, end = (json_object(ends.get(side), side).get("line") for side in ("start", "end"))
    if not isinstance(start, int):
        raise MeasureError("vitest's coverage holds a statement with no line")
    return start, end if isinstance(end, int) else start


def _pattern(job: Job, file: Changed) -> str:
    """The file as a glob from the project's directory, with its own brackets escaped."""
    path = Path(file.path).relative_to(job.suite.directory).as_posix()
    return _GLOB.sub(lambda m: f"\\{m[0]}", path)


def _installed(job: Job, package: str) -> Path | None:
    directories = [job.directory, *job.directory.parents]
    found = (d / "node_modules" / package for d in directories if d.is_relative_to(job.root))
    return next((p for p in found if p.is_dir()), None)


def _version(job: Job, package: str) -> str:
    found = _installed(job, package)
    text = _text(found / "package.json") if found else ""
    return str(json.loads(text).get("version", "")) if text else ""


def _adder(job: Job) -> str:
    directories = [job.directory, *job.directory.parents]
    for directory in (d for d in directories if d.is_relative_to(job.root)):
        for lock, command in _ADD.items():
            if (directory / lock).is_file():
                return command
    return "npm install -D"


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""
