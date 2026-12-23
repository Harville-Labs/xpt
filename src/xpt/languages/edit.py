"""Write accepted values into the source of a language in `xpt.languages.table`."""

from __future__ import annotations

import codecs
import re
from collections.abc import Sequence
from dataclasses import dataclass

from xpt.group import Group
from xpt.languages.locate import call_sha, scope_name
from xpt.languages.scan import Call, calls
from xpt.languages.table import Language
from xpt.languages.unwritable import Unwritable
from xpt.outcome import Outcome, Rewrite, too_large
from xpt.site import CallSite
from xpt.source import display_width


@dataclass(frozen=True, slots=True)
class _Edit:
    start: int
    end: int
    text: str


def rewrite(
    path: str, data: bytes, groups: Sequence[Group], language: Language, *, force: bool = False
) -> Rewrite:
    """Plan every accepted change to one file and apply them, last offset first."""
    bom = codecs.BOM_UTF8 if data.startswith(codecs.BOM_UTF8) else b""
    try:
        raw = data[len(bom) :].decode("utf-8")
    except UnicodeDecodeError as error:
        reason = f"{path} is not valid UTF-8 ({error.reason} at byte {error.start})."
        return Rewrite(data, tuple(Outcome(g, "skipped", reason) for g in groups))
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")
    found = calls(text, language.syntax)
    outcomes: list[Outcome] = []
    edits: list[_Edit] = []
    for g in groups:
        outcome, edit = _plan(path, text, found, g, language, force)
        if edit is not None and (reason := _unsafe(path, text, edit, edits, language)):
            outcome, edit = Outcome(g, "skipped", reason), None
        outcomes.append(outcome)
        if edit is not None:
            edits.append(edit)
    new = _applied(text, edits)
    return Rewrite(bom + new.replace("\n", newline).encode("utf-8"), tuple(outcomes))


def _unsafe(
    path: str, text: str, edit: _Edit, others: list[_Edit], language: Language
) -> str | None:
    """Why `edit` cannot join the others, or None when it changes only its own call."""
    if any(e.start < edit.end and edit.start < e.end for e in others):
        return f"{path}: this call overlaps another accepted call. Accept them one at a time."
    if not _landed(_applied(text, [*others, edit]), [*others, edit], language):
        return f"accepting would change more of {path} than this call. Please report this bug."
    return None


def _applied(text: str, edits: list[_Edit]) -> str:
    for edit in sorted(edits, key=lambda e: e.start, reverse=True):
        text = text[: edit.start] + edit.text + text[edit.end :]
    return text


def _plan(
    path: str, text: str, found: list[Call], group: Group, language: Language, force: bool
) -> tuple[Outcome, _Edit | None]:
    site = group.site
    if not group.acceptable or not isinstance(site, CallSite):
        return Outcome(group, "skipped", group.detail), None
    call = next(
        (
            c
            for c in found
            if c.callee == site.callee
            and scope_name(c) == site.qualname
            and c.ordinal == site.ordinal
        ),
        None,
    )
    if call is None:
        reason = (
            f"{path} no longer has {site.callee}() call {site.ordinal + 1} in {site.qualname}. "
            "Run the tests again."
        )
        return Outcome(group, "stale", reason), None
    where = f"{path}:{text.count(chr(10), 0, call.start) + 1}"
    given = len(call.args)
    if given not in (language.expected, language.expected + 1):
        reason = f"{where} has {given} arguments, so xpt cannot tell where the expected value goes."
        return Outcome(group, "skipped", reason), None
    if (given == language.expected) != (group.expected is None):
        reason = f"{where} does not have the arguments the run recorded. Please report this bug."
        return Outcome(group, "skipped", reason), None
    try:
        edit = _edit(text, call, group, language)
    except Unwritable as error:
        return Outcome(group, "skipped", f"{where} cannot be written: {error}."), None
    if text[edit.start : edit.end] == edit.text:
        return Outcome(group, "already_accepted", ""), None
    if call_sha(text, call) != site.arg_sha:
        return Outcome(group, "stale", f"{where} changed since the run. Run the tests again."), None
    added = edit.text.count("\n") - text.count("\n", edit.start, edit.end)
    if not force and (refused := too_large(group, path, added, language.file_call)):
        return refused, None
    return Outcome(group, "accepted", ""), edit


def _edit(text: str, call: Call, group: Group, language: Language) -> _Edit:
    """The expected argument to replace, or to add after the last one."""
    missing = len(call.args) == language.expected
    start, end = (call.args[-1][1],) * 2 if missing else call.args[language.expected]
    line = text[text.rfind("\n", 0, start) + 1 : start]
    indent = line[: len(line) - len(line.lstrip())]
    lead = ", " if missing else ""
    column = display_width(line.replace("\t", "    ") + lead)
    literal = language.write(group.actuals[0], text, indent, _unit(text), column)
    return _Edit(start, end, lead + literal)


def _unit(text: str) -> str:
    """One level of the file's indentation."""
    found = re.findall(r"^(\t| +)(?=\S)(?!\*)", text, re.MULTILINE)
    if any("\t" in f for f in found):
        return "\t"
    return " " * min((len(f) for f in found if len(f) > 1), default=2)


def _landed(new: str, edits: list[_Edit], language: Language) -> bool:
    """Whether each edit is one whole argument of the new text, so its brackets, quotes, and
    commas joined nothing else."""
    spans = {span for c in calls(new, language.syntax) for span in c.args}
    shift = 0
    for edit in sorted(edits, key=lambda e: e.start):
        lead = 2 if edit.text.startswith(", ") else 0
        start = edit.start + shift + lead
        if (start, start + len(edit.text) - lead) not in spans:
            return False
        shift += len(edit.text) - (edit.end - edit.start)
    return True
