"""Run one command to its end, or stop it and every process it started."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Literal

from xpt.mutation.mutant import MutateError

Stopped = Literal["timeout", "memory", "output"]

POLL = 0.5
MOST_OUTPUT = 64_000_000
KEPT_OUTPUT = 200_000


@dataclass(frozen=True, slots=True)
class Finished:
    """How a command ended. `stopped` says why xpt killed it, None when it ended itself.
    `memory` is the most its processes were seen to use together, in bytes."""

    code: int
    seconds: float
    output: str
    memory: int
    stopped: Stopped | None = None


def run(
    command: Sequence[str],
    cwd: Path,
    env: Mapping[str, str],
    *,
    timeout: float | None = None,
    memory: int | None = None,
) -> Finished:
    """Run `command` in its own process group. The group is killed when it takes longer than
    `timeout` seconds, uses more than `memory` bytes, or prints without end, when the caller is
    interrupted, and when the command itself ends, so nothing it started is left running."""
    start = time.monotonic()
    with tempfile.TemporaryFile() as output:
        try:
            child = subprocess.Popen(
                list(command),
                cwd=cwd,
                env=dict(env),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as error:
            raise MutateError(f"can't run {command[0]}: {error.strerror or error}.") from None
        peak = 0
        stopped: Stopped | None = None
        try:
            while stopped is None:
                left = POLL if timeout is None else min(POLL, start + timeout - time.monotonic())
                try:
                    child.wait(max(left, 0))
                    break
                except subprocess.TimeoutExpired:
                    peak = max(peak, _memory(child.pid))
                if timeout is not None and time.monotonic() - start >= timeout:
                    stopped = "timeout"
                elif memory is not None and peak > memory:
                    stopped = "memory"
                elif os.fstat(output.fileno()).st_size > MOST_OUTPUT:
                    stopped = "output"
        finally:
            _kill(child)
        seconds = time.monotonic() - start
        return Finished(child.returncode, seconds, _tail(output), peak, stopped)


def _kill(child: subprocess.Popen[bytes]) -> None:
    if os.name == "posix":
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signal.SIGKILL)
    else:
        child.kill()
    child.wait()


def _memory(group: int) -> int:
    """The resident memory of every process in `group`, 0 where `ps` can't say."""
    try:
        listed = subprocess.run(
            ["ps", "-A", "-o", "pgid=,rss="], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return 0
    rows = (line.split() for line in listed.splitlines())
    return sum(int(r[1]) * 1024 for r in rows if len(r) == 2 and r[0] == str(group))


def _tail(output: IO[bytes]) -> str:
    size = output.seek(0, os.SEEK_END)
    output.seek(max(0, size - KEPT_OUTPUT))
    return output.read().decode("utf-8", "replace")
