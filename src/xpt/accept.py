from __future__ import annotations

import dataclasses
import os
import subprocess
from collections import defaultdict
from collections.abc import Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from xpt import stored, xfmt
from xpt.atomic import replace
from xpt.flaky import accept_reason
from xpt.group import Group
from xpt.languages import edit
from xpt.languages.table import Language, for_path
from xpt.outcome import Outcome, Rewrite
from xpt.record import state_directory
from xpt.rewrite import rewrite
from xpt.site import CallSite, Unlocatable
from xpt.suspect import suspect


@dataclass(frozen=True, slots=True)
class AcceptResult:
    """One outcome per group, in the order given, and the project paths that were rewritten."""

    outcomes: tuple[Outcome, ...]
    changed: tuple[str, ...]


class AcceptError(Exception):
    pass


_FORCE_HINT = " Fix the code under test, or accept it with --force if it is right."


def accept(
    root: Path, groups: Iterable[Group], *, dry_run: bool = False, force: bool = False
) -> AcceptResult:
    """Write each acceptable group's actual value into its source file as the expected value.

    A group is written only when its expected argument's text still matches the run, and,
    unless `force`, when its actual value does not look broken (see `xpt.suspect`) and did
    not change between runs with the same source (see `xpt.flaky`). Each
    file is rewritten in one pass to a temporary file and moved into place, under an
    exclusive `.xpt/accept.lock`. A file that the project's xfmt had laid out is laid out
    again. A dry run reports the same result and writes nothing.
    """
    given = tuple(groups)
    outcomes: dict[int, Outcome] = {}
    by_path: dict[str, list[int]] = defaultdict(list)
    kept: list[tuple[int, str]] = []
    for i, g in enumerate(given):
        site = g.site
        if not g.acceptable or isinstance(site, Unlocatable):
            outcomes[i] = Outcome(g, "skipped", g.detail)
        elif not force and (found := suspect(g.expected, g.actuals[0])):
            outcomes[i] = Outcome(g, "suspect", found.reason + _FORCE_HINT)
        elif not force and g.volatile:
            outcomes[i] = Outcome(g, "suspect", accept_reason(g.volatile))
        elif site.file:
            kept.append((i, site.file))
        else:
            by_path[site.path].append(i)
    changed = []
    with lock(state_directory(root) / "accept.lock"):
        tidy = () if dry_run else xfmt.formatted(root, by_path)
        for path, indexes in sorted(by_path.items()):
            done = _accept_file(root, path, [given[i] for i in indexes], dry_run, force)
            outcomes.update(zip(indexes, done.outcomes, strict=True))
            if done.changed:
                changed.append(path)
        xfmt.format_files(root, [path for path in tidy if path in changed])
        for i, path in kept:
            outcomes[i], wrote = _accept_stored(root, path, given[i], dry_run)
            if wrote:
                changed.append(path)
    return AcceptResult(tuple(outcomes[i] for i in range(len(given))), tuple(changed))


@dataclass(frozen=True, slots=True)
class Accepted:
    """What `pytest --expect-accept` did after the session: the result for the named groups
    the run had, and the named ids it had no group for."""

    result: AcceptResult
    unknown: tuple[str, ...]


def after_session(root: Path, groups: Sequence[Group]) -> AcceptResult:
    """Accept groups the way `pytest --expect-create` and `--expect-accept` do after the session.

    A held lock skips every group with the lock's message instead of raising, so the session
    still ends with its report.
    """
    if not groups:
        return AcceptResult((), ())
    try:
        return accept(root, groups)
    except AcceptError as error:
        return AcceptResult(tuple(Outcome(g, "skipped", str(error)) for g in groups), ())


@dataclass(frozen=True, slots=True)
class _FileResult:
    outcomes: tuple[Outcome, ...]
    changed: bool


def _accept_stored(root: Path, path: str, group: Group, dry_run: bool) -> tuple[Outcome, bool]:
    """Write a value kept by `expect.file()`, and say whether the file changed."""
    file = (root / path).resolve()
    if not file.is_relative_to(root.resolve()):
        return Outcome(group, "skipped", f"{path} is not under {root.as_posix()}."), False
    try:
        new, old = stored.encode(path, group.actuals[0]), stored.read(file)
        if new == old:
            return Outcome(group, "already_accepted", ""), False
        if not isinstance(group.site, CallSite) or stored.sha(old) != group.site.arg_sha:
            reason = f"{path} changed since the run. Run the tests again."
            return Outcome(group, "stale", reason), False
        if not dry_run:
            file.parent.mkdir(parents=True, exist_ok=True)
            replace(file, new)
    except OSError as error:
        return Outcome(group, "skipped", f"{path} could not be written: {error.strerror}."), False
    except UnicodeEncodeError as error:
        return Outcome(group, "skipped", f"{path} cannot hold the text: {error.reason}."), False
    return Outcome(group, "accepted", ""), True


def _accept_file(
    root: Path, path: str, groups: list[Group], dry_run: bool, force: bool
) -> _FileResult:
    def skipped(reason: str) -> _FileResult:
        return _FileResult(tuple(Outcome(g, "skipped", reason) for g in groups), False)

    file = (root / path).resolve()
    if not file.is_relative_to(root.resolve()) or not file.is_file():
        return skipped(
            f"{path} is not a file under {root.as_posix()}. Run accept from the project root."
        )
    try:
        data = file.read_bytes()
    except OSError as error:
        return skipped(f"{path} could not be read: {error.strerror}.")
    language = for_path(path)
    if language is None:
        planned = rewrite(path, data, groups, force=force)
    else:
        planned = edit.rewrite(path, data, groups, language, force=force)
        planned = _formatted(planned, data, language)
    if planned.data == data:
        return _FileResult(planned.outcomes, False)
    if dry_run:
        return _FileResult(planned.outcomes, True)
    try:
        replace(file, planned.data)
    except OSError as error:
        return skipped(f"{path} could not be written: {error.strerror}. It was left unchanged.")
    return _FileResult(planned.outcomes, True)


def _formatted(planned: Rewrite, before: bytes, language: Language) -> Rewrite:
    """The planned file as the language's formatter leaves it, when it was formatted before.
    Formatters write Unix line ends, so a file with Windows ones gets them back."""
    if planned.data == before or not language.formatter:
        return planned
    old = before.replace(b"\r\n", b"\n")
    if _format(old, language) != old:
        return planned
    new = _format(planned.data.replace(b"\r\n", b"\n"), language)
    if new is None:
        return planned
    return dataclasses.replace(planned, data=new.replace(b"\n", b"\r\n") if old != before else new)


def _format(data: bytes, language: Language) -> bytes | None:
    try:
        done = subprocess.run(language.formatter, input=data, capture_output=True, check=False)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


@contextmanager
def lock(lock: Path) -> Generator[None]:
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        shown = lock.as_posix()
        raise AcceptError(
            f"{shown} exists, so another xpt command is writing to .xpt/. "
            f"If none is, delete {shown} and run the command again."
        ) from None
    try:
        os.write(fd, str(os.getpid()).encode("ascii"))
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)
