"""Run a language's own tools to read its dependency graph."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from xpt.environment import inherited
from xpt.reach.model import ReachError

TIMEOUT = 120


def run(command: Sequence[str], directory: Path) -> str:
    """What `command` prints. Raises ReachError when it can't start or fails."""
    name = " ".join([Path(command[0]).name, command[1]])
    try:
        done = subprocess.run(
            list(command),
            cwd=directory,
            env=inherited(NO_COLOR="1"),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            check=False,
        )
    except OSError as error:
        raise ReachError(f"{command[0]} could not start: {error.strerror or error}") from None
    except subprocess.TimeoutExpired:
        raise ReachError(f"{name} took longer than {TIMEOUT} seconds") from None
    if done.returncode != 0:
        said = done.stderr.strip().splitlines()
        raise ReachError(f"{name} failed: {said[-1].strip() if said else done.returncode}")
    return done.stdout


def relative(root: Path, path: str) -> str | None:
    """`path` relative to the repository, None when it is outside."""
    if not path:
        return None
    real = Path(os.path.realpath(path))
    base = Path(os.path.realpath(root))
    return real.relative_to(base).as_posix() if real.is_relative_to(base) else None


def strings(value: object) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []
