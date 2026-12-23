from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from xpt.group import Group

OutcomeStatus = Literal["accepted", "already_accepted", "stale", "skipped", "suspect", "large"]

MAX_ADDED_LINES = 200


@dataclass(frozen=True, slots=True)
class Outcome:
    """What accept did with one group. `reason` says why it was not written."""

    group: Group
    status: OutcomeStatus
    reason: str


@dataclass(frozen=True, slots=True)
class Rewrite:
    """A file's new bytes, equal to the old ones when nothing was accepted."""

    data: bytes
    outcomes: tuple[Outcome, ...]


def unless_accepted(outcome: Outcome, reason: str) -> Outcome:
    if outcome.status != "accepted":
        return outcome
    return Outcome(outcome.group, "skipped", reason)


def too_large(group: Group, path: str, added: int, call: str = "expect.file") -> Outcome | None:
    """The refusal of an edit that would add `added` lines, or None when that is few enough."""
    if added <= MAX_ADDED_LINES:
        return None
    reason = (
        f'it would add {added} lines to {path}. Use {call}("NAME.json") to keep the expected '
        "value in its own file, or accept it with --force."
    )
    return Outcome(group, "large", reason)
