"""A merged `xpt probe` file, read back as data: values are rebuilt with `from_json`, never
evaluated."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from xpt import frames
from xpt.diff import diff
from xpt.path import format_path
from xpt.record import SCHEMA_VERSION
from xpt.report import MAX_CHANGES, MAX_CHARS, cut, show
from xpt.traceback import collapse
from xpt.value import InvalidValue, Json, Value, from_json, to_json


class ProbeError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Named:
    """One recorded name: its value tree, the type of a value xpt cannot serialize, or the
    exception `--expr` raised."""

    name: str
    value: Value | None = None
    unsupported: str | None = None
    error: str | None = None

    def shown(self, width: int | None = MAX_CHARS) -> str:
        if self.value is not None:
            return show(self.value, width)
        return cut(self.unsupported or f"<raised {self.error}>", width)


@dataclass(frozen=True, slots=True)
class Hit:
    pid: int
    seq: int
    function: str
    chain: tuple[str, ...]
    values: tuple[Named, ...]


@dataclass(frozen=True, slots=True)
class Process:
    pid: int
    reached: int
    hits: int
    when_errors: int
    when_error: str | None
    error: str | None
    tracer: str | None


@dataclass(frozen=True, slots=True)
class Probed:
    """A merged probe file: what was probed, every recorded hit, and each process's counts."""

    path: str
    line: int
    expr: str | None
    when: str | None
    max_hits: int
    exit_code: int
    hits: tuple[Hit, ...]
    processes: tuple[Process, ...]

    @property
    def reached(self) -> int:
        return sum(p.reached for p in self.processes)

    @property
    def when_errors(self) -> int:
        return sum(p.when_errors for p in self.processes)

    @property
    def process_count(self) -> int:
        return len({p.pid for p in self.processes} | {h.pid for h in self.hits})

    @property
    def total(self) -> int:
        """Hits counted in every process, including those past `max_hits`; a process that
        exited without writing its counts counts its recorded hits."""
        counted = {p.pid: p.hits for p in self.processes}
        for h in self.hits:
            counted[h.pid] = max(counted.get(h.pid, 0), h.seq)
        return sum(counted.values())


def load(path: Path) -> Probed:
    """Read a merged probe file back as data, naming the line of anything malformed."""
    header: dict[str, Any] | None = None
    hits: list[Hit] = []
    processes: list[Process] = []
    for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            record = json.loads(text)
            kind = record["kind"]
            if kind == "probe":
                header = record
            elif kind == "hit":
                hits.append(_hit(record))
            elif kind == "process":
                processes.append(_process(record))
            else:
                raise ValueError(f"unknown kind {kind!r}")
        except (ValueError, KeyError, TypeError, InvalidValue) as error:
            raise ProbeError(f"{path}:{number} is not a probe record: {error}") from None
    if header is None:
        raise ProbeError(f"{path} has no probe header line.")
    return Probed(
        path=str(header["path"]),
        line=int(header["line"]),
        expr=header.get("expr"),
        when=header.get("when"),
        max_hits=int(header["max_hits"]),
        exit_code=int(header["exit_code"]),
        hits=tuple(hits),
        processes=tuple(processes),
    )


def _hit(record: dict[str, Any]) -> Hit:
    chain = tuple(f"{c['path']}:{int(c['line'])} in {c['function']}" for c in record["chain"])
    values = []
    for v in record["values"]:
        name = str(v["name"])
        if "value" in v:
            values.append(Named(name, value=from_json(v["value"])))
        elif "unsupported" in v:
            values.append(Named(name, unsupported=str(v["unsupported"])))
        else:
            values.append(Named(name, error=str(v["error"])))
    return Hit(
        int(record["pid"]), int(record["seq"]), str(record["function"]), chain, tuple(values)
    )


def _process(record: dict[str, Any]) -> Process:
    return Process(
        int(record["pid"]),
        int(record["reached"]),
        int(record["hits"]),
        int(record["when_errors"]),
        record.get("when_error"),
        record.get("error"),
        record.get("tracer"),
    )


def changed(before: Hit, after: Hit, width: int | None = MAX_CHARS) -> list[str]:
    """The paths whose values differ between two hits, as `path: old -> new`."""
    old = {n.name: n for n in before.values}
    out: list[str] = []
    for new in after.values:
        was = old.pop(new.name, None)
        if was is None:
            out.append(f"{new.name}: added {new.shown(width)}")
        elif was.value is not None and new.value is not None:
            for c in diff(was.value, new.value).changes:
                at = format_path(c.path, new.name)
                if c.expected is None and c.actual is not None:
                    out.append(f"{at}: added {show(c.actual, width)}")
                elif c.actual is None and c.expected is not None:
                    out.append(f"{at}: removed {show(c.expected, width)}")
                elif c.expected is not None and c.actual is not None:
                    out.append(f"{at}: {show(c.expected, width)} -> {show(c.actual, width)}")
        elif was.shown(None) != new.shown(None):
            out.append(f"{new.name}: {was.shown(width)} -> {new.shown(width)}")
    out += [f"{name}: removed" for name in old]
    return out


def _times(n: int) -> str:
    return "once" if n == 1 else f"{n} times"


def _from(chain: Sequence[str]) -> str:
    return ", ".join(reversed(frames.keep(collapse(list(chain)))))


def lines(probed: Probed, where: str, limit: int = MAX_CHANGES) -> list[str]:
    """The text summary: how often the line was hit, the first hit's values, and for each
    later hit only what changed since the hit before it."""
    at = f"{probed.path}:{probed.line}"
    out: list[str] = []
    total = probed.total
    count = probed.process_count
    if total == 0:
        out.append(_never(probed, at))
    else:
        head = f"{at} hit {_times(total)}"
        if count > 1:
            head += f" in {count} processes"
        if len(probed.hits) < total:
            head += f", recorded {len(probed.hits)}"
        out.append(head + (f", --expr {probed.expr}" if probed.expr else ""))
    out += _notes(probed)
    previous: Hit | None = None
    for n, hit in enumerate(probed.hits[: limit + 1], 1):
        chain = f" from {_from(hit.chain)}" if hit.chain else ""
        if previous is None:
            out.append(f"  hit 1 in {hit.function}{chain}:")
            out += [f"    {v.name} = {v.shown()}" for v in hit.values] or ["    (no locals)"]
        else:
            moved = chain if hit.chain != previous.chain or hit.pid != previous.pid else ""
            diffs = changed(previous, hit)
            shown = diffs[:limit] + ([f"... {len(diffs) - limit} more"] if diffs[limit:] else [])
            out.append(f"  hit {n}{moved}: {'; '.join(shown) if shown else 'same'}")
        previous = hit
    if (hidden := len(probed.hits) - (limit + 1)) > 0:
        out.append(f"  ... {hidden} more recorded hits")
    out.append(f"Recorded in {where}. Exit code {probed.exit_code}.")
    return out


def _never(probed: Probed, at: str) -> str:
    count = probed.process_count
    if count == 0:
        return (
            f"{at} was never hit, and no Python process loaded the probe. The command must "
            "run Python without -I or -E, which ignore PYTHONPATH."
        )
    processes = f"in {count} Python process{'es' if count > 1 else ''}"
    if probed.when and probed.reached:
        return f"{at} was reached {_times(probed.reached)} {processes}, but --when was never true."
    return f"{at} was never hit {processes}."


def _notes(probed: Probed) -> list[str]:
    out = []
    when_errors = probed.when_errors
    if when_errors:
        first = next(p.when_error for p in probed.processes if p.when_error)
        hits = "hit" if when_errors == 1 else "hits"
        out.append(f"  --when raised {first} on {when_errors} {hits}, counted as false")
    out += [f"  process {p.pid}: {p.error}" for p in probed.processes if p.error]
    return out


def to_data(probed: Probed, where: str) -> dict[str, Json]:
    return {
        "schema_version": SCHEMA_VERSION,
        "command": "probe",
        "file": where,
        "path": probed.path,
        "line": probed.line,
        "expr": probed.expr,
        "when": probed.when,
        "max_hits": probed.max_hits,
        "exit_code": probed.exit_code,
        "hits": probed.total,
        "reached": probed.reached,
        "processes": probed.process_count,
        "when_errors": probed.when_errors,
        "tracers": sorted({p.tracer for p in probed.processes if p.tracer}),
        "errors": [p.error for p in probed.processes if p.error],
        "records": [_hit_data(h) for h in probed.hits],
    }


def _hit_data(hit: Hit) -> dict[str, Json]:
    values: list[Json] = []
    for v in hit.values:
        if v.value is not None:
            values.append({"name": v.name, "value": to_json(v.value)})
        elif v.unsupported is not None:
            values.append({"name": v.name, "unsupported": v.unsupported})
        else:
            values.append({"name": v.name, "error": v.error})
    return {
        "pid": hit.pid,
        "hit": hit.seq,
        "function": hit.function,
        "chain": list(hit.chain),
        "values": values,
    }
