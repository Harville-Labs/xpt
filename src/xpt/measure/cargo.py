"""Coverage of a Cargo workspace, from rustc's own instrumentation read with the toolchain's
llvm-tools.

A wrapper adds `-C instrument-coverage` for the workspace's own crates only, so dependencies
build as usual and the project's rustflags hold. The build goes to `target/xpt-coverage`, so it
never replaces the project's own.
"""

from __future__ import annotations

import json
import os
import shlex
from pathlib import Path

from xpt import atomic, environment
from xpt.measure import lcov
from xpt.measure.model import Job, Measured, MeasureError, output, stream
from xpt.record import json_object

_SCRIPT = '#!/bin/sh\nexec {program}"$@" -C instrument-coverage\n'
_BATCH = "@{program}%* -C instrument-coverage\r\n"


def measure(job: Job) -> Measured:
    tools = _tools(job.directory)
    metadata = output(["cargo", "metadata", "--no-deps", "--format-version", "1"], job.directory)
    target = Path(str(json_object(json.loads(metadata), "metadata")["target_directory"]))
    target /= "xpt-coverage"
    env = {
        "CARGO_TARGET_DIR": str(target),
        "RUSTC_WORKSPACE_WRAPPER": str(_wrapper(target, "instrument")),
        "RUSTDOC": str(_wrapper(target, "instrument-doc", environment.rustdoc())),
        "LLVM_PROFILE_FILE": str(job.scratch / "%p-%8m.profraw"),
    }
    built = output([*job.suite.command, "--no-run", "--message-format=json"], job.directory, env)
    code = stream(job.suite.command, job.directory, env)
    profiles = [str(p) for p in job.scratch.glob("*.profraw")]
    if not profiles:
        return Measured(code, {f.path: f.not_loaded() for f in job.changed})
    listed, merged = job.scratch / "profiles", job.scratch / "merged"
    listed.write_text("\n".join(profiles), encoding="utf-8")
    output(
        [str(tools / "llvm-profdata"), "merge", "-sparse", "-f", str(listed), "-o", str(merged)],
        job.directory,
    )
    objects = [a for p in _executables(built) for a in ("-object", p)]
    report = output(
        [
            str(tools / "llvm-cov"),
            "export",
            "-format=lcov",
            f"-instr-profile={merged}",
            *objects[1:],
        ],
        job.directory,
    )
    counted = lcov.read(report, job.root, job.directory)
    files = {}
    for f in job.changed:
        if f.path in counted:
            code_lines = f.outline.code
            files[f.path] = {n: ran for n, ran in counted[f.path].items() if n in code_lines}
    return Measured(code, files)


def _tools(directory: Path) -> Path:
    sysroot = Path(output(["rustc", "--print", "sysroot"], directory).strip())
    version = output(["rustc", "-vV"], directory).splitlines()
    host = next(line.removeprefix("host: ") for line in version if line.startswith("host: "))
    tools = sysroot / "lib" / "rustlib" / host / "bin"
    if not any((tools / f"llvm-cov{suffix}").is_file() for suffix in ("", ".exe")):
        raise MeasureError("it needs llvm-tools. Install it with rustup component add llvm-tools")
    return tools


def _wrapper(target: Path, name: str, program: str = "") -> Path:
    """The program Cargo runs in place of rustc, or of rustdoc, which builds the documentation
    tests: on Linux they record nothing unless they are linked for it. It keeps its path, which
    Cargo hashes, so a second run builds only what changed."""
    target.mkdir(parents=True, exist_ok=True)
    windows = os.name == "nt"
    path = target / f"{name}{'.cmd' if windows else '.sh'}"
    if program:
        program = f'"{program}" ' if windows else f"{shlex.quote(program)} "
    text = (_BATCH if windows else _SCRIPT).format(program=program).encode()
    if not path.is_file() or path.read_bytes() != text:
        atomic.replace(path, text)
    path.chmod(0o755)
    return path


def _executables(built: str) -> list[str]:
    found = []
    for line in built.splitlines():
        if line.startswith("{"):
            message = json_object(json.loads(line), "message")
            if isinstance(program := message.get("executable"), str):
                found.append(program)
    return found
