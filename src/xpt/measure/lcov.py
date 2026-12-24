"""Read the line counts of an lcov file, which `bun test` and llvm-cov write."""

from __future__ import annotations

import os
from pathlib import Path


def read(text: str, root: Path, directory: Path) -> dict[str, dict[int, bool]]:
    """Whether each line ran, by path relative to `root`. The file's own relative paths start
    in `directory`. Files outside `root` are left out."""
    base = Path(os.path.realpath(root))
    found: dict[str, dict[int, bool]] = {}
    current: dict[int, bool] | None = None
    for line in text.splitlines():
        kind, _, value = line.partition(":")
        if kind == "SF":
            path = Path(os.path.realpath(directory / value))
            inside = path.is_relative_to(base)
            current = found.setdefault(path.relative_to(base).as_posix(), {}) if inside else None
        elif kind == "DA" and current is not None:
            number, count = value.split(",")[:2]
            current[int(number)] = current.get(int(number), False) or int(count) > 0
    return found
