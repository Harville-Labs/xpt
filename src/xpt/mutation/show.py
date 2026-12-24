"""How `xpt mutate` prints what it found."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from xpt.languages.table import for_path
from xpt.mutation.engine import Mutation, Survivor
from xpt.mutation.mutant import Mutant
from xpt.report import MAX_CHARS, cut
from xpt.value import Json

MOST_TESTS = 3
MOST_SURVIVORS = 10
_EXPECT = {"Go": "xpt.Expect(t, ...)", "Rust": "expect!(...)"}


def lines(m: Mutation) -> list[str]:
    out = [line for s in m.survivors[:MOST_SURVIVORS] for line in _survivor(s)]
    if hidden := len(m.survivors) - MOST_SURVIVORS:
        if hidden > 0:
            out.append(f"{hidden} more that no test noticed. --json lists them all.")
    out += _unreached(m.unreached)
    if m.untested:
        out.append(f"No test runner found for {', '.join(m.untested)}, so nothing there was tried.")
    if m.unstable:
        out.append(
            f"These tests caught a break but also fail without one now, so they are flaky and what "
            f"they caught is in doubt: {', '.join(m.unstable)}"
        )
    if m.interrupted:
        out.append(f"Interrupted. {_count(m.left_out, 'break')} not tried.")
    elif m.left_out:
        out.append(
            f"Time is up: {_count(m.left_out, 'break')} not tried in {m.budget:g}s. "
            "Name fewer files, or raise --budget."
        )
    return [*out, _summary(m)]


def _survivor(s: Survivor) -> list[str]:
    m = s.mutant
    shown = s.tests[:MOST_TESTS]
    more = f", and {len(s.tests) - len(shown)} more" if len(s.tests) > len(shown) else ""
    return [
        f"{m.path}:{m.line}{f' {m.function}' if m.function else ''}: no test noticed this break",
        f"  - {cut(m.before, MAX_CHARS)}",
        f"  + {cut(m.after, MAX_CHARS)}",
        f"  ran: {', '.join(shown)}{more}",
        f"  next: {next_step(m)}",
    ]


def next_step(m: Mutant) -> str:
    """The test to write or strengthen."""
    step = f"strengthen a test. {m.advice[0].upper()}{m.advice[1:]}"
    if m.kind == "raise":
        return f"{step}."
    language = for_path(m.path)
    call = "expect(...)" if language is None else _EXPECT.get(language.name, "expect(...)")
    return f"{step}, with {call}."


def _unreached(mutants: Sequence[Mutant]) -> list[str]:
    grouped: dict[str, set[int]] = defaultdict(set)
    for m in mutants:
        grouped[m.path].add(m.line)
    return [
        f"{path}: no test runs {'line' if len(found) == 1 else 'lines'} {_ranges(sorted(found))}. "
        "Write one first."
        for path, found in grouped.items()
    ]


def _ranges(numbers: Sequence[int]) -> str:
    spans: list[list[int]] = []
    for n in numbers:
        if spans and n == spans[-1][1] + 1:
            spans[-1][1] = n
        else:
            spans.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in spans)


def _summary(m: Mutation) -> str:
    since = f" (since {m.since})" if m.since else ""
    if not m.made:
        return f"No code to break in the chosen lines{since}."
    survived, stopped = m.outcomes["survived"], m.outcomes["stopped"]
    tried = m.outcomes.total() - m.outcomes["invalid"]
    ended = f" ({stopped} by running without end)" if stopped else ""
    invalid = m.outcomes["invalid"]
    skipped = f" {_count(invalid, 'break')} did not compile and {_was(invalid)} dropped." * bool(
        invalid
    )
    return (
        f"Tests caught {m.outcomes['caught'] + stopped} of {_count(tried, 'break')}{ended} and "
        f"missed {survived}, in {m.seconds:.0f}s{since}.{skipped}"
    )


def _was(n: int) -> str:
    return "was" if n == 1 else "were"


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def to_json(m: Mutation) -> dict[str, Json]:
    return {
        "since": m.since,
        "budget": m.budget,
        "seconds": round(m.seconds, 3),
        "interrupted": m.interrupted,
        "made": m.made,
        "caught": m.outcomes["caught"],
        "stopped": m.outcomes["stopped"],
        "survived": m.outcomes["survived"],
        "invalid": m.outcomes["invalid"],
        "left_out": m.left_out,
        "survivors": [
            {**_mutant(s.mutant), "tests": list(s.tests), "next": next_step(s.mutant)}
            for s in m.survivors
        ],
        "unreached": [_mutant(u) for u in m.unreached],
        "untested": list(m.untested),
        "unstable": list(m.unstable),
    }


def _mutant(m: Mutant) -> dict[str, Json]:
    return {
        "path": m.path,
        "line": m.line,
        "function": m.function,
        "kind": m.kind,
        "before": m.before,
        "after": m.after,
    }
