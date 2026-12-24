from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from xpt import (
    affected,
    apiview,
    convert,
    decisions,
    env,
    flaky,
    init,
    render,
    runners,
    trace,
    uncovered,
)
from xpt.accept import AcceptResult, accept, lock
from xpt.changed import ChangedCode, Diff, changed_code
from xpt.changes import GitError, changes
from xpt.environment import inherited
from xpt.group import Group, group, missing, pick
from xpt.languages.table import for_path
from xpt.measure import select as measure
from xpt.mutation import engine
from xpt.mutation import show as mutation_show
from xpt.reach import report as reach_report
from xpt.reach.model import Selection
from xpt.reach.select import Reach
from xpt.record import DIRECTORY, latest_run, load_run, run_ids
from xpt.site import CallSite, SiteKey, short_ids
from xpt.value import Json
from xpt.verify import accepted_tests, rerun


class UsageError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Output:
    """A command's result in both forms, and its exit code."""

    code: int
    lines: list[str]
    data: dict[str, Json]


Command = Callable[[argparse.Namespace, Path], Output]


@dataclass(frozen=True, slots=True)
class _Run:
    id: str
    groups: tuple[Group, ...]
    run_option: str


def _load(root: Path, run: str | None) -> _Run:
    groups = decisions.mark(group(load_run(root, run)), decisions.load_rejections(root))
    id = run or latest_run(root)
    groups = flaky.mark(groups, flaky.find(flaky.load_history(root), id))
    return _Run(id, groups, f" --run {run}" if run else "")


def _pick(run: _Run, ids: Sequence[str]) -> list[Group]:
    chosen, unknown = pick(run.groups, ids)
    if unknown:
        raise UsageError(
            f"no group {', '.join(unknown)} in run {run.id}. Run xpt failures to list the ids."
        )
    return chosen


def failures(args: argparse.Namespace, root: Path) -> Output:
    run = _load(root, args.run)
    return Output(
        1 if run.groups else 0,
        render.failures_lines(run.id, run.groups, run.run_option),
        {"run": run.id, "groups": [render.group_json(g) for g in run.groups]},
    )


def _changed(
    root: Path, run: _Run, groups: Sequence[Group], since: str | None
) -> dict[str, ChangedCode]:
    """The changed code each group's tests ran, by group id. git runs only when the run
    has a trace."""
    found = trace.load(root, run.id)
    diff: Diff = GitError("no trace")
    if found is not None:
        try:
            diff = changes(root, since)
        except GitError as error:
            diff = error
    return {g.id: changed_code(root, found, g.tests, diff) for g in groups if g.id is not None}


def show(args: argparse.Namespace, root: Path) -> Output:
    run = _load(root, args.run)
    [g] = _pick(run, [args.id])
    changed = _changed(root, run, [g], args.since).get(g.id or "")
    data = render.group_json(g)
    if changed is not None:
        data["changed_code"] = render.changed_json(changed)
    return Output(
        0,
        render.show_lines(g, args.full, run.run_option, changed),
        {"run": run.id, "group": data},
    )


def accept_command(args: argparse.Namespace, root: Path) -> Output:
    chosen = [bool(args.ids), args.all, args.missing].count(True)
    if chosen == 0:
        raise UsageError(
            "xpt accept needs ids, --missing, or --all. Nothing was accepted. "
            "Run xpt failures to list the ids."
        )
    if chosen > 1:
        raise UsageError("give ids, --missing, or --all, not more than one.")
    if args.verify and args.dry_run:
        raise UsageError(
            "--verify reruns the tests after writing, so it can't be used with --dry-run."
        )
    run = _load(root, args.run)
    if args.all:
        groups, target = [g for g in run.groups if not g.rejected], "--all"
    elif args.missing:
        groups, target = missing(run.groups), "--missing"
    else:
        groups, target = _pick(run, args.ids), " ".join(args.ids)
    if args.force:
        target += " --force"
    data: dict[str, Json] = {"run": run.id, "dry_run": args.dry_run}
    if not groups:
        empty = render.accept_json(AcceptResult((), ()))
        return Output(0, [f"Nothing to accept in run {run.id}."], data | empty)
    if args.verify and any(for_path(g.site.path) for g in groups):
        raise UsageError("--verify reruns only pytest tests. Accept without it, then run xpt test.")
    changed = _changed(root, run, groups, args.since)
    result = accept(root, groups, dry_run=args.dry_run, force=args.force)
    written = all(o.status in ("accepted", "already_accepted") for o in result.outcomes)
    lines = render.accept_lines(
        result, args.dry_run, run.run_option, target, verified=args.verify, changed=changed
    )
    data |= render.accept_json(result, changed)
    if not args.verify:
        return Output(0 if written else 1, lines, data)
    checked = rerun(root, accepted_tests(result.outcomes))
    code = 0 if written and checked.passed is not False else 1
    return Output(
        code, lines + render.rerun_lines(checked), data | {"verify": render.rerun_json(checked)}
    )


def _paths(root: Path, given: Sequence[Path]) -> list[Path]:
    under = [(root / p).resolve() for p in given or ["."]]
    if missing_paths := [str(p) for p in under if not p.is_dir()]:
        raise UsageError(f"{', '.join(missing_paths)} is not a directory.")
    return under


def test_command(args: argparse.Namespace, root: Path) -> Output:
    root = root.resolve()
    if args.affected:
        return _test_affected(args, root)
    if args.since is not None:
        raise UsageError("--since chooses the tests to run only with --affected.")
    if args.argv:
        chosen = [runners.Suite("command", ".", tuple(args.argv))]
    else:
        chosen = _reach(root, _paths(root, args.paths)).suites
    return _tested(root, chosen)


def _test_affected(args: argparse.Namespace, root: Path) -> Output:
    if args.argv:
        raise UsageError("--affected chooses the tests itself, so give no command.")
    found = _reach(root, _paths(root, args.paths)).changed(args.since)
    lines = reach_report.lines(found)
    data = {"affected": reach_report.to_json(found)}
    chosen = [c for s in found for c in s.commands]
    if not chosen:
        empty: dict[str, Json] = {"run": None, "suites": [], "groups": []}
        return Output(0, [*lines, "Nothing to run."], empty | data)
    tested = _tested(root, chosen)
    return Output(tested.code, [*lines, *tested.lines], tested.data | data)


def _reach(root: Path, under: Sequence[Path]) -> Reach:
    try:
        return Reach.of(root, under)
    except runners.ProjectError as error:
        raise UsageError(str(error)) from None


def _tested(root: Path, chosen: Sequence[runners.Suite]) -> Output:
    id, done = runners.run(
        root, chosen, lambda s: print(f"Running {s.runner} in {s.directory}", file=sys.stderr)
    )
    run = _load(root, id)
    failed = bool(run.groups) or not all(runners.passed(r) for r in done)
    return Output(
        1 if failed else 0,
        runners.lines(id, done, run.groups),
        {
            "run": id,
            "suites": [runners.to_json(r) for r in done],
            "groups": [render.group_json(g) for g in run.groups],
        },
    )


def reject(args: argparse.Namespace, root: Path) -> Output:
    run = _load(root, args.run)
    outcomes = decisions.reject(root, run.id, _pick(run, args.ids))
    return Output(
        1 if any(o.status == "skipped" for o in outcomes) else 0,
        render.reject_lines(outcomes),
        {"run": run.id, "outcomes": [render.outcome_json(o) for o in outcomes]},
    )


def runs(args: argparse.Namespace, root: Path) -> Output:
    recorded = run_ids(root)
    latest = latest_run(root) if (root / DIRECTORY / "latest").is_file() else None
    every = sorted({*recorded, *([latest] if latest else [])}, reverse=True)
    rows = [(r, r == latest, len(group(load_run(root, r))) if r in recorded else 0) for r in every]
    return Output(
        0,
        render.runs_lines(rows),
        {"runs": [{"id": r, "latest": latest, "failures": n} for r, latest, n in rows]},
    )


def flaky_command(args: argparse.Namespace, root: Path) -> Output:
    history = flaky.load_history(root)
    found: dict[SiteKey, tuple[CallSite, tuple[flaky.Volatile, ...]]] = {}
    for key, seen in history.items():
        last = seen[-1]
        if paths := flaky.volatile(history, key, last.run):
            found[key] = (last.site, paths)
    ids = short_ids(s.site for seen in history.values() for s in seen)
    sites = sorted(
        ((ids[key], site, paths) for key, (site, paths) in found.items()),
        key=lambda s: (s[1].path, s[1].line, s[1].ordinal),
    )
    runs = run_ids(root)
    return Output(
        1 if sites else 0,
        render.flaky_sites_lines(sites, len(runs)),
        {
            "runs": list(runs),
            "sites": [render.flaky_site_json(*s) for s in sites],
        },
    )


def clean(args: argparse.Namespace, root: Path) -> Output:
    directory = root / DIRECTORY
    if not directory.is_dir():
        return Output(0, ["Nothing to clean, .xpt/ does not exist."], {"removed": False})
    with lock(directory / "accept.lock"):
        shutil.rmtree(directory)
    return Output(0, ["Removed .xpt/."], {"removed": True})


def init_command(args: argparse.Namespace, root: Path) -> Output:
    result = init.init(root, init.probe(), inherited(), dry_run=args.dry_run, mcp=args.mcp)
    return Output(
        0 if all(c.ok for c in result.checks) else 1,
        init.lines(result, args.dry_run),
        init.to_json(result, args.dry_run),
    )


def convert_command(args: argparse.Namespace, root: Path) -> Output:
    result = convert.convert(root, args.paths, dry_run=args.dry_run)
    retry = " ".join(["xpt convert", *(p.as_posix() for p in args.paths)])
    return Output(
        0,
        convert.lines(result, args.dry_run, retry),
        convert.to_json(result, args.dry_run),
    )


def env_command(args: argparse.Namespace, root: Path) -> Output:
    return Output(*env.command(root, args.name, inherited()))


def api_command(args: argparse.Namespace, root: Path) -> Output:
    result = apiview.listing(
        args.target, args.depth, args.grep, args.limit, use_import=args.use_import
    )
    return Output(0, apiview.lines(result), apiview.to_json(result))


def coverage_command(args: argparse.Namespace, root: Path) -> Output:
    command = command_argv(args.argv)
    if args.from_coverage is not None and command:
        raise UsageError(
            "--from-coverage reads coverage.py's data and runs nothing, so give no command."
        )
    root = root.resolve()
    try:
        if args.from_coverage is None and not command:
            found = measure.coverage(root, _reach(root, [root]).suites, args.since)
            return _coverage(found, full=args.full)
        diff = changes(root, args.since)
    except GitError as error:
        raise UsageError(
            f"xpt coverage reports changed lines from git, and {error}. "
            "Run it inside a git repository with git installed."
        ) from None
    files = uncovered.changed_files(root, diff)
    source: uncovered.Source = "xpt" if args.from_coverage is None else "coverage.py"
    tests: int | None = None
    stale: list[str] = []
    if not files:
        executed = uncovered.Executed({})
    elif args.from_coverage is None:
        tests, executed = uncovered.run(command, root)
    else:
        data = args.from_coverage if args.from_coverage.is_absolute() else root / args.from_coverage
        executed = uncovered.read_coverage_py(data, root)
        stale = uncovered.edited_after(root, files, data.stat().st_mtime)
    found = uncovered.report(files, executed, diff.since, source, tests=tests, stale=stale)
    return _coverage(found, full=args.full)


def _coverage(found: uncovered.Coverage, *, full: bool) -> Output:
    unmeasured = any(s.problem for s in found.suites)
    code = 1 if found.not_run or found.tests or unmeasured else 0
    return Output(code, uncovered.lines(found, full=full), uncovered.to_json(found))


def mutate_command(args: argparse.Namespace, root: Path) -> Output:
    budget = engine.BUDGET if args.budget is None else args.budget
    if budget <= 0:
        raise UsageError("--budget must be a number of seconds above 0.")
    result = engine.mutate(
        root,
        args.paths,
        since=args.since,
        everything=args.all,
        budget=budget,
        command=args.argv,
        say=engine.progress,
    )
    missed = result.survivors or result.unreached or result.unstable
    code = 130 if result.interrupted else 1 if missed else 0
    return Output(code, mutation_show.lines(result), mutation_show.to_json(result))


def affected_projects(root: Path, since: str | None) -> tuple[Selection, ...] | None:
    """What the changes reach in each project, None when pytest's map alone answers."""
    try:
        reach = Reach.of(root)
    except runners.ProjectError:
        return None
    return None if reach.only_pytest else reach.changed(since)


def affected_command(args: argparse.Namespace, root: Path) -> Output:
    projects = affected_projects(root, args.since)
    if projects is not None:
        shown = reach_report.lines(projects)
        if any(s.commands for s in projects):
            shown.append(" ".join(["Next: xpt test --affected", *_since(args.since)]))
        return Output(0, shown, reach_report.to_json(projects))
    result = affected.affected(root, args.since)
    data = affected.to_json(result)
    lines = affected.lines(result)
    if result.everything is None and result.tests:
        lines.append("Next: xpt affected -- pytest")
    return Output(0, lines, data)


def _since(ref: str | None) -> list[str]:
    return [] if ref is None else ["--since", ref]


def command_argv(argv: Sequence[str]) -> list[str]:
    return list(argv[1:] if argv[:1] == ["--"] else argv)
