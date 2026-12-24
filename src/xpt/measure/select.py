"""`xpt coverage` without a command: run each project that has changed lines with its own
coverage tool, and join what they say into one report."""

from __future__ import annotations

import tempfile
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from xpt import changes, uncovered
from xpt.languages.functions import outline
from xpt.languages.table import LANGUAGES, for_path
from xpt.measure import cargo, golang, typescript
from xpt.measure.model import Changed, Job, Lines, Measured, MeasureError
from xpt.reach.split import owner
from xpt.reach.text import BY_RUNNER, is_test
from xpt.runners import Suite

_TOOLS: Mapping[str, Callable[[Job], Measured]] = {
    "vitest": typescript.vitest,
    "bun": typescript.bun,
    "go": golang.measure,
    "cargo": cargo.measure,
}
_MEASURE_TESTS = frozenset({"cargo"})
PATTERNS = ("*.py", *sorted(f"*{e}" for language in LANGUAGES for e in language.extensions))


@dataclass
class _Found:
    """What every suite's tool says about the changed files. `lines` holds the lines with code
    and `ran` those that ran, both by path."""

    lines: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    ran: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    imported: set[str] = field(default_factory=set)

    def add(self, path: str, lines: Lines) -> None:
        self.lines[path] |= lines.keys()
        self.ran[path] |= {n for n, ran in lines.items() if ran}


def coverage(root: Path, suites: Sequence[Suite], since: str | None) -> uncovered.Coverage:
    """Raises GitError when there is no diff."""
    diff = changes.changes(root, since, PATTERNS)
    python = {f.path: f for f in uncovered.changed_files(root, diff)}
    others = {f.path: f for f in _changed(root, diff)}
    found, runs = _Found(), []
    for suite in suites:
        if suite.runner == "pytest":
            files = [f for p, f in python.items() if _owns(suites, suite, p)]
            if files:
                runs.append(_pytest(root, suite, files, found))
            continue
        mine = tuple(f for p, f in others.items() if _owns(suites, suite, p))
        if suite.runner not in _MEASURE_TESTS:
            mine = tuple(f for f in mine if not is_test(f.path, f.text))
        if mine:
            runs.append(_measure(root, suite, mine, found))
    left_out = [
        f
        for f in others.values()
        if f.path not in found.lines and f.lines & f.outline.bodies() and _counts(suites, f)
    ]
    files = [
        *python.values(),
        *(
            _file(f, frozenset(found.lines[f.path]))
            for f in others.values()
            if f.path in found.lines
        ),
        *(_file(f, f.lines) for f in left_out),
    ]
    executed = uncovered.Executed(
        {p: frozenset(ran) for p, ran in found.ran.items()},
        frozenset(found.imported),
        frozenset(found.ran),
    )
    codes = [r.code for r in runs if r.code is not None]
    tests = max(codes, key=abs, default=None)
    files.sort(key=lambda f: f.path)
    return uncovered.report(files, executed, diff.since, "xpt", tests=tests, suites=runs)


def _changed(root: Path, diff: changes.Changes) -> Iterable[Changed]:
    lines: dict[str, set[int]] = defaultdict(set)
    for h in diff.hunks:
        lines[h.path].update(h.lines)
    for path, numbers in sorted(lines.items()):
        language = for_path(path)
        if language is None:
            continue
        try:
            text = (root / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        yield Changed(path, frozenset(numbers), text, outline(text, language))


def _owns(suites: Sequence[Suite], suite: Suite, path: str) -> bool:
    """Whether `suite` is the nearest project above `path` for the file's language."""
    suffix = PurePosixPath(path).suffix
    speaking = [s for s in suites if suffix in BY_RUNNER[s.runner].extensions]
    return suite in speaking and owner(speaking, path) == suite.directory


def _counts(suites: Sequence[Suite], file: Changed) -> bool:
    """Whether a file no tool measured is worth naming: not a test file its tool leaves out."""
    runners = {s.runner for s in suites if _owns(suites, s, file.path)}
    return bool(runners & _MEASURE_TESTS) or not is_test(file.path, file.text)


def _file(file: Changed, lines: frozenset[int]) -> uncovered.ChangedFile:
    chosen = file.lines & lines
    names = {n: file.outline.at(n) for n in chosen}
    return uncovered.ChangedFile(
        file.path, chosen, frozenset(), tuple(file.text.split("\n")), names
    )


def _pytest(
    root: Path, suite: Suite, files: Iterable[uncovered.ChangedFile], found: _Found
) -> uncovered.SuiteRun:
    try:
        code, executed = uncovered.run(suite.command, root, root / suite.directory)
    except uncovered.CoverageError as error:
        return uncovered.SuiteRun(suite, None, str(error).removesuffix("."))
    found.imported |= executed.imported
    for f in files:
        ran = executed.lines.get(f.path, frozenset())
        found.add(f.path, {n: n in ran for n in f.lines})
    return uncovered.SuiteRun(suite, code)


def _measure(
    root: Path, suite: Suite, files: tuple[Changed, ...], found: _Found
) -> uncovered.SuiteRun:
    with tempfile.TemporaryDirectory(prefix="xpt-coverage-") as scratch:
        try:
            measured = _TOOLS[suite.runner](Job(root, suite, files, Path(scratch).resolve()))
        except MeasureError as error:
            return uncovered.SuiteRun(suite, None, str(error))
    for path, lines in measured.files.items():
        found.add(path, lines)
    return uncovered.SuiteRun(suite, measured.code)
