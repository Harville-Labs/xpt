"""Keep the files that accept writes the way xfmt lays them out, in projects that use it."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

_SECONDS = 60


def formatted(root: Path, paths: Iterable[str]) -> tuple[str, ...]:
    """The paths that a project's xfmt has nothing to change in."""
    ours = tuple(p for p in paths if (root / p).is_file() and _uses_xfmt((root / p).resolve()))
    done = _run(root, "--check", "--only", "format", *ours) if ours else None
    if done is None or done.returncode not in (0, 1):
        return ()
    return tuple(
        p for p in ours if not any(line.startswith(f"{p}:") for line in done.stdout.splitlines())
    )


def format_files(root: Path, paths: Iterable[str]) -> None:
    """Lay the files out. What xfmt reports about them is for the project's own run of it."""
    if ours := tuple(paths):
        _run(root, *ours)


def _uses_xfmt(file: Path) -> bool:
    for folder in file.parents:
        if (folder / "xfmt.toml").is_file():
            return True
        if (folder / ".git").exists():
            return False
    return False


def _run(root: Path, *arguments: str) -> subprocess.CompletedProcess[str] | None:
    program = shutil.which("xfmt")
    if program is None:
        return None
    try:
        return subprocess.run(
            [program, "--no-scripts", *arguments],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
