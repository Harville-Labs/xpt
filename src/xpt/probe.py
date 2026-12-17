"""`xpt probe FILE:LINE -- command`: record the values at one line without editing source.

The command runs with `startup/` first on `PYTHONPATH` and `XPT_PROBE` set, so each
Python process it starts loads the line tracer in `startup/_xpt_probe.py`. That tracer
imports `observe()` from here on the first hit, records the frame's locals (or `--expr`) as
value trees with the project call chain, and appends them to a file of its own. When the
command ends, the files are merged into `.xpt/probes/<id>.jsonl` and summarized.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import CodeType, FrameType
from typing import Any, NoReturn

from xpt import frames
from xpt.probed import ProbeError, lines, load, to_data
from xpt.record import SCHEMA_VERSION, new_run_id, state_directory
from xpt.serialize import serialize
from xpt.summary import limits
from xpt.traceback import (
    Hooks,
    placeholder,
    project_root,
    run_child,
    startup_path,
    visible_locals,
)
from xpt.value import Json, to_json

ENV = "XPT_PROBE"
TRACER_ENV = "XPT_PROBE_TRACER"
PROBES = "probes"
KEEP_PROBES = 5
MAX_HITS = 100
MAX_VALUE_CHARS = 100_000
USAGE = "xpt probe FILE:LINE [--expr EXPR] [--when COND] [--max-hits N] [--json] -- command"


@dataclass(frozen=True, slots=True)
class Target:
    file: Path
    line: int
    when: str | None = None


# ---- in the probed process ----------------------------------------------------------------

_hooks: dict[str, Hooks] = {}


def observe(frame: FrameType, expr: CodeType | None, expr_text: str | None, root: str) -> Json:
    """One hit of the probed line: its function, the project call chain outermost first,
    and the frame's locals, or `expr` evaluated in the frame, as value trees."""
    if expr is None or expr_text is None:
        values = [_named(name, value) for name, value in visible_locals(frame)]
    else:
        try:
            values = [_named(expr_text, eval(expr, frame.f_globals, frame.f_locals))]
        except Exception as error:
            values = [{"name": expr_text, "error": frames.one_line(error)}]
    return {
        "function": frame.f_code.co_qualname,
        "chain": _chain(frame, root),
        "values": values,
    }


def _named(name: str, value: object) -> dict[str, Json]:
    try:
        tree = to_json(serialize(value))
    except Exception:
        return {"name": name, "unsupported": placeholder(value)}
    size = len(json.dumps(tree, ensure_ascii=False))
    if size > MAX_VALUE_CHARS:
        return {"name": name, "unsupported": f"{placeholder(value)[:-1]}, {size} chars>"}
    return {"name": name, "value": tree}


def _chain(frame: FrameType, root: str) -> list[Json]:
    hooks = _hooks.get(root)
    if hooks is None:
        hooks = _hooks[root] = Hooks(Path(root), Path.cwd(), limits(0))
    chain: list[Json] = []
    caller = frame.f_back
    while caller is not None:
        path, project = hooks.place(caller.f_code.co_filename)
        if project:
            chain.append(
                {"path": path, "line": caller.f_lineno, "function": caller.f_code.co_qualname}
            )
        caller = caller.f_back
    return chain[::-1]


# ---- in xpt probe -------------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ProbeError(f"{message}. Run xpt probe --help for usage.")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="xpt probe",
        usage=USAGE,
        description="Run a command and record the values at one line of a Python file, "
        "without editing the source or starting a debugger.",
    )
    parser.add_argument(
        "target", metavar="FILE:LINE", help="the line, optionally followed by 'if COND'"
    )
    parser.add_argument("--expr", help="record this expression instead of the locals")
    parser.add_argument("--when", help="record only hits where this condition is true")
    parser.add_argument(
        "--max-hits",
        type=int,
        default=MAX_HITS,
        metavar="N",
        help=f"record the first N hits in each process (default: {MAX_HITS})",
    )
    parser.add_argument("--json", action="store_true", help="print one JSON object on stdout")
    return parser


def main(argv: Sequence[str]) -> int:
    argv = list(argv)
    split = argv.index("--") if "--" in argv else len(argv)
    options, command = argv[:split], argv[split + 1 :]
    try:
        args = _parser().parse_args(options)
        if not command:
            raise ProbeError(f"xpt probe needs a command after --, as in {USAGE}.")
        if args.max_hits < 1:
            raise ProbeError("--max-hits must be 1 or more.")
        target = parse_target(args.target)
        when = args.when if target.when is None else target.when
        if args.when is not None and target.when is not None:
            raise ProbeError("give the condition once, with --when or after 'if' in FILE:LINE.")
        return probe(target.file, target.line, command, args.expr, when, args.max_hits, args.json)
    except ProbeError as error:
        print(f"xpt: error: {error}", file=sys.stderr)
        return 2


def parse_target(text: str) -> Target:
    where, _, when = text.partition(" if ")
    file, colon, line = where.strip().rpartition(":")
    if not colon or not file or not line.isdigit() or int(line) < 1:
        raise ProbeError(f"{text!r} is not FILE:LINE, as in src/app/parse.py:42.")
    return Target(Path(file), int(line), when.strip() or None)


def executable_lines(file: Path) -> set[int]:
    """The lines of `file` that hold code, from every code object compiling it makes."""
    try:
        source = file.read_bytes()
    except OSError as error:
        raise ProbeError(f"cannot read {file}: {error.strerror or error}.") from None
    try:
        code = compile(source, str(file), "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as error:
        raise ProbeError(f"{file} does not compile: {error}.") from None
    lines: set[int] = set()
    todo = [code]
    while todo:
        current = todo.pop()
        lines.update(line for _, _, line in current.co_lines() if line is not None)
        todo.extend(c for c in current.co_consts if isinstance(c, CodeType))
    return lines


def _check(file: Path, line: int, shown: str) -> None:
    if not file.is_file():
        raise ProbeError(f"there is no file {shown}.")
    lines = executable_lines(file)
    if line in lines:
        return
    before = max((n for n in lines if n < line), default=None)
    after = min((n for n in lines if n > line), default=None)
    near = " and ".join(str(n) for n in (before, after) if n is not None)
    hint = f" The nearest executable lines are {near}." if near else ""
    raise ProbeError(
        f"{shown}:{line} is not an executable line: it is blank, a comment, or past the end "
        f"of the file, so it can never be hit.{hint}"
    )


def _compiles(text: str | None, option: str) -> None:
    if text is None:
        return
    try:
        compile(text, f"<xpt probe {option}>", "eval")
    except SyntaxError as error:
        raise ProbeError(f"{option} {text!r} is not a Python expression: {error.msg}.") from None


def probe(
    file: Path,
    line: int,
    command: Sequence[str],
    expr: str | None = None,
    when: str | None = None,
    max_hits: int = MAX_HITS,
    as_json: bool = False,
) -> int:
    """Run `command` with the probe on `file:line`, print the summary, and return the
    command's exit code."""
    cwd = Path.cwd()
    root = project_root(cwd)
    absolute = (cwd / file).resolve()
    shown = frames.project_path(absolute, root.resolve()) or file.as_posix()
    _check(absolute, line, shown)
    _compiles(expr, "--expr")
    _compiles(when, "--when")
    directory = state_directory(root) / PROBES
    directory.mkdir(exist_ok=True)
    id = new_run_id()
    parts = directory / f"{id}.d"
    config = {
        "file": str(absolute),
        "line": line,
        "expr": expr,
        "when": when,
        "max_hits": max_hits,
        "out": str(parts),
        "root": str(root),
        "home": str(Path(__file__).resolve().parent.parent),
        "tracer": os.environ.get(TRACER_ENV, "auto"),
    }
    env = dict(os.environ)
    env[ENV] = json.dumps(config)
    env["PYTHONPATH"] = startup_path(env)
    code = _run(command, env, as_json)
    header: dict[str, Json] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "probe",
        "id": id,
        "path": shown,
        "line": line,
        "expr": expr,
        "when": when,
        "max_hits": max_hits,
        "command": list(command),
        "exit_code": code,
    }
    merged = merge(parts, directory / f"{id}.jsonl", header)
    _prune(directory)
    probed = load(merged)
    where = merged.relative_to(root).as_posix() if merged.is_relative_to(root) else str(merged)
    if as_json:
        print(json.dumps(to_data(probed, where), ensure_ascii=False, allow_nan=False))
    else:
        sys.stderr.write("\n".join(lines(probed, where)) + "\n")
        sys.stderr.flush()
    return code


def _run(command: Sequence[str], env: dict[str, str], as_json: bool) -> int:
    """Run the command; under --json its stdout goes to stderr, so stdout holds only the
    JSON object."""
    stdout: Any = None
    if as_json:
        sys.stdout.flush()
        try:
            stdout = sys.stderr.fileno()
        except (AttributeError, OSError, ValueError):
            stdout = subprocess.PIPE
    code, out = run_child(command, env, stdout)
    if isinstance(out, bytes):
        sys.stderr.write(out.decode("utf-8", "replace"))
    return code


def merge(parts: Path, target: Path, header: dict[str, Json]) -> Path:
    """Merge each process's file into one JSON Lines file, hits in time order, and remove
    the per-process files. A line a killed process left half written is dropped."""
    hits: list[dict[str, Any]] = []
    processes: list[dict[str, Any]] = []
    for part in sorted(parts.glob("*.jsonl")) if parts.is_dir() else []:
        for text in part.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                (hits if record.get("kind") == "hit" else processes).append(record)
    hits.sort(key=lambda h: (h.get("time", 0), h.get("pid", 0), h.get("seq", 0)))
    with target.open("w", encoding="utf-8", newline="\n") as out:
        for record in [header, *hits, *processes]:
            out.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    shutil.rmtree(parts, ignore_errors=True)
    return target


def _prune(directory: Path) -> None:
    for old in sorted(directory.glob("*.jsonl"))[:-KEEP_PROBES]:
        old.unlink(missing_ok=True)
