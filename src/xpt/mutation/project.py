"""A temporary copy of the project, uncommitted changes included, that the breaks are made in,
so the user's own files are never written."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

from xpt.environment import COVERAGE, RUN_DIRECTORY, inherited
from xpt.mutation.mutant import MutateError

MOST_IGNORED = 200_000_000
_REBUILT = frozenset({
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    ".xpt",
    ".tox",
    ".nox",
    ".DS_Store",
    "target",
})


@dataclass(frozen=True, slots=True)
class Copy:
    """`original` is the repository and `top` its copy. `root` is the copy of the project root
    inside it. `left_out` names the ignored files that were too large to copy."""

    original: Path
    top: Path
    root: Path
    left_out: tuple[str, ...]

    def inside(self, path: Path) -> Path | None:
        """Where the copy keeps the original's `path`, None for a path outside the project."""
        if not path.is_relative_to(self.original):
            return None
        return self.top / path.relative_to(self.original)


@contextlib.contextmanager
def copied(root: Path) -> Generator[Copy, None, None]:
    """Copy the repository around `root`, and delete the copy at the end."""
    original = Path(_git(root, "rev-parse", "--show-toplevel").strip()).resolve()
    temporary = Path(tempfile.mkdtemp(prefix="xpt-mutate-")).resolve()
    try:
        top = temporary / original.name
        _clone(original, top)
        _tracked(original, top)
        left_out = _ignored(original, top)
        yield Copy(original, top, top / root.relative_to(original), tuple(left_out))
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def environment(**changes: str) -> dict[str, str]:
    """The environment for a command in the copy. Git's own variables, which a git hook sets,
    would send its git commands to the user's repository, and xpt's own would send its records
    to the run that is going on."""
    kept = {
        k: v
        for k, v in inherited().items()
        if k not in (COVERAGE, RUN_DIRECTORY) and (not k.startswith("GIT_") or "CONFIG" in k)
    }
    return {**kept, **changes}


def _git(cwd: Path, *arguments: str) -> str:
    try:
        done = subprocess.run(
            ["git", *arguments],
            cwd=cwd,
            env={**environment(), "GIT_OPTIONAL_LOCKS": "0"},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",
            check=False,
        )
    except OSError as error:
        raise MutateError(f"can't run git: {error.strerror or error}.") from None
    if done.returncode != 0:
        said = done.stderr.strip().splitlines() or ["it gave no reason"]
        raise MutateError(f"git {arguments[0]} failed: {said[-1]}")
    return done.stdout


def _clone(original: Path, top: Path) -> None:
    """Give the copy a repository of its own that borrows the original's objects, for tests
    that read the project's history. Its remote leads nowhere, so no test can push."""
    _git(original, "clone", "--quiet", "--shared", "--no-checkout", str(original), str(top))
    _git(top, "remote", "set-url", "origin", str(top / "no-remote"))
    with contextlib.suppress(MutateError):
        _git(top, "reset", "--quiet")


def _tracked(original: Path, top: Path) -> None:
    listed = _git(original, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
    for name in dict.fromkeys(listed.split("\0")):
        if name and not name.endswith("/") and os.path.lexists(original / name):
            _copy(original, top, name)


def _ignored(original: Path, top: Path) -> list[str]:
    """Copy the ignored files tests may need, such as built modules and `.env`. Environments
    and packages are linked, and caches are left to be built again."""
    listed = _git(
        original, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"
    )
    room, left_out = MOST_IGNORED, []
    for name in (n.rstrip("/") for n in listed.split("\0") if n):
        path = original / name
        if path.name in _REBUILT or not os.path.lexists(path) or (path / ".git").exists():
            continue
        if path.name == "node_modules" and not path.is_symlink():
            _packages(original, top, path)
        elif (path / "pyvenv.cfg").is_file():
            (top / name).parent.mkdir(parents=True, exist_ok=True)
            (top / name).symlink_to(path)
        elif (size := _size(path)) > room:
            left_out.append(name)
        else:
            room -= size
            _copy(original, top, name)
    return left_out


def _copy(original: Path, top: Path, name: str) -> None:
    source, target = original / name, top / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        leads = Path(os.readlink(source))
        inside = leads.is_absolute() and leads.is_relative_to(original)
        target.symlink_to(top / leads.relative_to(original) if inside else leads)
    elif source.is_dir():
        shutil.copytree(
            source,
            target,
            symlinks=True,
            dirs_exist_ok=True,
            ignore=lambda _, names: [n for n in names if n in _REBUILT or n == ".git"],
        )
    elif source.is_file():
        shutil.copy2(source, target)


def _packages(original: Path, top: Path, directory: Path) -> None:
    """Link each installed package. A link to a package of the same workspace leads to its
    copy, or its tests would import the original code."""
    target = top / directory.relative_to(original)
    target.mkdir(parents=True, exist_ok=True)
    for entry in directory.iterdir():
        if entry.name.startswith("@") and not entry.is_symlink():
            _packages(original, top, entry)
            continue
        if entry.name.startswith((".vite", ".cache")):
            continue
        leads = entry.resolve()
        own = leads.is_relative_to(original) and "node_modules" not in leads.parts
        (target / entry.name).symlink_to(top / leads.relative_to(original) if own else entry)


def _size(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        return path.lstat().st_size
    return sum(
        Path(directory, name).lstat().st_size
        for directory, _, names in os.walk(path)
        for name in names
    )
