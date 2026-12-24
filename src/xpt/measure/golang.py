"""Coverage of a Go module from `go test -coverprofile`, which counts blocks of statements."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from pathlib import Path

from xpt.measure.model import Changed, Job, Lines, Measured, output, stream

_BLOCK = re.compile(r"(.+):(\d+)\.(\d+),(\d+)\.(\d+) \d+ (\d+)")
_LIST = '{{.ImportPath}}\t{{.Dir}}\t{{join .GoFiles " "}} {{join .CgoFiles " "}}'

_Block = tuple[tuple[int, int], tuple[int, int]]


def measure(job: Job) -> Measured:
    profile = job.scratch / "go.cov"
    *command, packages = job.suite.command
    code = stream(
        [*command, f"-coverprofile={profile}", "-coverpkg=./...", packages], job.directory
    )
    blocks = _read(profile)
    names = _names(job)
    return Measured(
        code,
        {
            f.path: _lines(f, blocks[names[f.path]]) if names[f.path] in blocks else f.not_loaded()
            for f in job.changed
            if f.path in names
        },
    )


def _names(job: Job) -> dict[str, str]:
    """The name the profile gives each file that the module builds here, by its path."""
    base = Path(os.path.realpath(job.root))
    names = {}
    for line in output(["go", "list", "-e", "-f", _LIST, "./..."], job.directory).splitlines():
        package, directory, files = line.split("\t")
        inside = Path(os.path.realpath(directory)).relative_to(base)
        names.update({(inside / f).as_posix(): f"{package}/{f}" for f in files.split()})
    return names


def _read(profile: Path) -> dict[str, dict[_Block, bool]]:
    """Whether each block ran, by file. Every test binary lists every block, so they join."""
    blocks: dict[str, dict[_Block, bool]] = defaultdict(dict)
    if profile.is_file():
        for line in profile.read_text(encoding="utf-8").splitlines():
            if m := _BLOCK.fullmatch(line):
                block = ((int(m[2]), int(m[3])), (int(m[4]), int(m[5])))
                blocks[m[1]][block] = blocks[m[1]].get(block, False) or int(m[6]) > 0
    return blocks


def _lines(file: Changed, blocks: dict[_Block, bool]) -> Lines:
    """Each line takes the smallest block around its first token, or the blocks that sit whole
    on it, as in a function of one line. Any other line that starts in no block, such as a
    signature or a `case`, holds no statement."""
    found = {}
    for line, column in file.outline.code.items():
        around = [b for b in blocks if b[0] <= (line, column) < b[1]]
        if around:
            smallest = min(around, key=lambda b: (b[1][0] - b[0][0], b[1][1] - b[0][1]))
            found[line] = blocks[smallest]
        elif whole := [b for b in blocks if b[0][0] == b[1][0] == line]:
            found[line] = all(blocks[b] for b in whole)
    return found
