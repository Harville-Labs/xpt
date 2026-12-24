from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from xpt import affected, apiview, convert, init, probe, traceback, uncovered
from xpt.accept import AcceptError
from xpt.commands import (
    Command,
    Output,
    UsageError,
    accept_command,
    affected_command,
    affected_projects,
    api_command,
    clean,
    command_argv,
    convert_command,
    coverage_command,
    env_command,
    failures,
    flaky_command,
    init_command,
    mutate_command,
    reject,
    runs,
    show,
    test_command,
)
from xpt.mutation.engine import BUDGET
from xpt.mutation.mutant import MutateError
from xpt.reach.model import Selection
from xpt.record import SCHEMA_VERSION, RecordError


def _affected_run(args: argparse.Namespace, command: list[str]) -> int:
    """Run `command` with the selected tests, or with none to run them all, and exit as it
    does. Nothing selected runs nothing, unless --all-if-empty."""
    if args.json:
        raise UsageError("--json prints the selection; drop it to run the tests.")
    root: Path = args.root
    projects = affected_projects(root, args.since)
    if projects is None:
        result = affected.affected(root, args.since)
    else:
        result = _pytest_selection(projects)
    lines = affected.lines(result)
    tests = [p.test for p in result.tests]
    if result.everything is None and not tests:
        if not args.all_if_empty:
            print("\n".join([*lines, "Nothing to run."]), flush=True)
            return 0
        lines.append("Running every test, as --all-if-empty asks.")
    if command[0] == "pytest":
        command = [sys.executable, "-m", "pytest", *command[1:]]
    print("\n".join(lines), flush=True)
    try:
        return subprocess.run([*command, *tests], cwd=root, check=False).returncode
    except OSError as error:
        raise UsageError(f"can't run {command[0]}: {error.strerror or error}") from None


def _pytest_selection(projects: Sequence[Selection]) -> affected.Affected:
    for s in projects:
        if (s.suite.runner, s.suite.directory) == ("pytest", "."):
            return affected.Affected(s.since, s.tests, s.everything)
    raise UsageError(
        "a command gets pytest ids, and the root holds no pytest project. "
        "Run xpt test --affected to run the tests of every project."
    )


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise UsageError(f"{message}. Run {self.prog} --help for usage.")


def _json_only() -> _Parser:
    parent = _Parser(add_help=False)
    parent.add_argument("--json", action="store_true", help="print one JSON object")
    return parent


def _parser() -> argparse.ArgumentParser:
    common = _Parser(add_help=False)
    common.add_argument("--json", action="store_true", help="print one JSON object")
    common.add_argument("--root", type=Path, default=Path(), help="the project root (default: .)")
    picked = _Parser(add_help=False)
    picked.add_argument("--run", help="a run id from xpt runs (default: the latest run)")
    since = _Parser(add_help=False)
    since.add_argument(
        "--since",
        metavar="REF",
        help="the git ref to diff the changed code against (default: the merge base with "
        "the default branch, or HEAD)",
    )

    parser = _Parser(
        prog="xpt",
        description="Review, accept, and reject recorded expect() failures, set a project up "
        "for xpt, convert assert-equals tests, and list changed lines no test ran.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Command, help: str, *parents: _Parser) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help, parents=[common, *parents])
        sub.set_defaults(handler=handler)
        return sub

    sub = add("test", test_command, "run every project's tests, in any language, and report once")
    sub.usage = (
        "xpt test [--json] [--root ROOT] [--affected [--since REF]] [path ...] "
        "| xpt test [--json] -- command [arg ...]"
    )
    sub.add_argument(
        "--affected", action="store_true", help="only the tests the changed code can reach"
    )
    sub.add_argument("--since", metavar="REF", help="with --affected, the git ref to diff against")
    sub.add_argument("paths", nargs="*", type=Path, metavar="path", help="only projects in these")
    add("failures", failures, "list the failed call sites of a run, with their diffs", picked)
    sub = add("show", show, "show one call site", picked, since)
    sub.add_argument("id")
    sub.add_argument("--full", action="store_true", help="lift the change and length limits")
    sub = add("accept", accept_command, "write actual values into the test source", picked, since)
    sub.add_argument("ids", nargs="*", metavar="id")
    sub.add_argument("--all", action="store_true", help="every acceptable call site")
    sub.add_argument("--missing", action="store_true", help="only empty expectations")
    sub.add_argument("--dry-run", action="store_true", help="report and write nothing")
    sub.add_argument(
        "--force", action="store_true", help="accept values that look broken, such as exceptions"
    )
    sub.add_argument(
        "--verify", action="store_true", help="rerun the tests that observed the accepted sites"
    )
    sub = add("reject", reject, "record actual values as bugs, never to be offered", picked)
    sub.add_argument("ids", nargs="+", metavar="id")
    add("runs", runs, "list recorded runs")
    add("flaky", flaky_command, "list call sites whose values change between stored runs")
    add("clean", clean, "delete .xpt/ and every recorded value")
    sub = add("init", init_command, "add xpt's agent instructions to AGENTS.md and check pytest")
    sub.add_argument("--dry-run", action="store_true", help="report and write nothing")
    sub.add_argument("--mcp", action="store_true", help="also add xpt mcp to .mcp.json")
    sub = add(
        "affected",
        affected_command,
        "list the tests that ran the changed code, or run them with -- pytest [args]",
    )
    sub.add_argument(
        "--since",
        metavar="REF",
        help="the git ref to diff against (default: the commit the map was built at)",
    )
    sub.add_argument(
        "--all-if-empty",
        action="store_true",
        help="run every test when the changes select none, instead of nothing",
    )
    sub.add_argument("argv", nargs=argparse.REMAINDER, metavar="-- command")
    sub = add("convert", convert_command, "rewrite assert x == literal as expect(x, literal)")
    sub.add_argument("paths", nargs="+", type=Path, metavar="path")
    sub.add_argument("--dry-run", action="store_true", help="report and write nothing")
    sub = add("env", env_command, "report the interpreter, shadowed modules, and lockfile drift")
    sub.add_argument("name", nargs="?", help="a module to locate without importing it")
    sub = commands.add_parser(
        "api",
        help="list compact signatures of an installed package, module, class, or function",
        parents=[_json_only()],
    )
    sub.set_defaults(handler=api_command, root=Path())
    sub.add_argument("target", help="a dotted name, as in json, json.dumps, or pathlib.Path")
    sub.add_argument("--depth", type=int, default=0, help="also list submodules this deep")
    sub.add_argument("--grep", metavar="WORD", help="only names that contain WORD")
    sub.add_argument(
        "--limit", type=int, default=apiview.LIMIT, help="most names to list, 0 for all"
    )
    sub.add_argument(
        "--import",
        dest="use_import",
        action="store_true",
        help="import the module to read what its source and stubs can't show; runs its code",
    )
    sub = commands.add_parser(
        "run",
        help="run a command whose Python processes print compact tracebacks",
        usage="xpt run [-v] -- command [arg ...]",
    )
    sub.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="raise the limits; -vv prints Python's full traceback",
    )
    sub.add_argument("argv", nargs=argparse.REMAINDER, metavar="command")
    sub = add(
        "coverage",
        coverage_command,
        "run the tests and list the changed lines none of them ran, grouped by function",
        since,
    )
    sub.usage = (
        "xpt coverage [--since REF] [--json] [--full] "
        "[-- PYTEST [ARG ...] | --from-coverage [PATH]]"
    )
    sub.add_argument("--full", action="store_true", help="lift the line and length limits")
    sub.add_argument(
        "--from-coverage",
        nargs="?",
        const=Path(".coverage"),
        type=Path,
        metavar="PATH",
        help="read the lines that ran from coverage.py's data file (default: .coverage) "
        "instead of running a command",
    )
    sub.add_argument("argv", nargs=argparse.REMAINDER, metavar="command")
    sub = add(
        "mutate",
        mutate_command,
        "break each changed line in a copy, run its tests, and list the breaks no test noticed",
        since,
    )
    sub.usage = (
        "xpt mutate [--since REF | --all] [--budget SECONDS] [--json] [--root ROOT] "
        "[path[:line] ...] [-- command [arg ...]]"
    )
    sub.add_argument("paths", nargs="*", metavar="path[:line]", help="only these files or lines")
    sub.add_argument("--all", action="store_true", help="every line, changed or not")
    sub.add_argument(
        "--budget",
        type=float,
        default=BUDGET,
        metavar="SECONDS",
        help="how long to try breaks for, after one run of the tests (default: %(default)g)",
    )
    sub = commands.add_parser("mcp", help="serve the review commands as MCP tools over stdio")
    sub.add_argument("--root", type=Path, default=Path(), help="the project root (default: .)")
    commands.add_parser(
        "probe", help="record the values at one line while a command runs", usage=probe.USAGE
    )
    return parser


def _run(argv: Sequence[str], verbose: int) -> int:
    command = command_argv(argv)
    if not command:
        raise UsageError("xpt run needs a command, as in xpt run -- python app.py.")
    return traceback.run(command, verbose)


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["probe"]:
        return probe.main(argv[1:])
    command: list[str] = []
    if argv[:1] in (["test"], ["mutate"]) and "--" in argv:
        at = argv.index("--")
        argv, command = argv[:at], argv[at + 1 :]
    try:
        args = _parser().parse_args(argv)
        if args.command in ("test", "mutate"):
            args.argv = command
        if args.command == "run":
            return _run(args.argv, args.verbose)
        if args.command == "affected" and (command := command_argv(args.argv)):
            return _affected_run(args, command)
        if args.command == "mcp":
            from xpt import mcp

            return mcp.main(args.root)
        output: Output = args.handler(args, args.root)
    except (
        UsageError,
        RecordError,
        AcceptError,
        convert.ConvertError,
        init.InitError,
        apiview.ApiError,
        uncovered.CoverageError,
        MutateError,
    ) as error:
        print(f"xpt: error: {error}", file=sys.stderr)
        return 2
    if args.json:
        payload = {"schema_version": SCHEMA_VERSION, "command": args.command, **output.data}
        print(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    else:
        print("\n".join(output.lines))
    return output.code
