"""pytest, which can run only the tests that reached a broken line."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from xpt import affected, trace
from xpt.mutation.mutant import Mutant, MutateError
from xpt.mutation.process import Finished, run
from xpt.mutation.project import Copy, environment
from xpt.mutation.suite import Outcome, limit, memory_limit, tail
from xpt.record import RecordError, json_object

PLUGIN = Path(__file__).parent / "plugin"
CHECKED_SECONDS = 10.0
_SHOWN = 5
_NO_TESTS = 5
_FIND_IMPORTS = """
import json, sys
found = [p for p in sys.path if p]
for finder in sys.meta_path:
    mapping = getattr(sys.modules.get(getattr(finder, "__module__", "")), "MAPPING", None)
    if isinstance(mapping, dict):
        found += [str(p).replace("\\\\", "/").rpartition("/")[0] for p in mapping.values()]
print(json.dumps(found))
"""


@dataclass(frozen=True, slots=True)
class _Said:
    """What the plugin wrote about one run. `root` is pytest's root directory."""

    root: Path
    seconds: Mapping[str, float]
    failed: tuple[str, ...]
    original: tuple[str, ...]
    parallel: bool


@dataclass(slots=True)
class PytestSuite:
    """`directory` is where pytest starts, inside the copy, and `arguments` are the user's."""

    copy: Copy
    name: str
    directory: Path
    arguments: tuple[str, ...]
    _python: str = ""
    _env: dict[str, str] = field(default_factory=dict)
    _root: Path = Path()
    _ran: Mapping[str, trace.Lines] = field(default_factory=dict)
    _seconds: Mapping[str, float] = field(default_factory=dict)
    _alone: tuple[str, ...] = ()
    _startup: float = 0.0
    _memory: int = 0
    _caught: Counter[str] = field(default_factory=Counter)

    def prepare(self, mutants: Sequence[Mutant]) -> None:
        self._python = _interpreter(self.copy, self.directory)
        self._env = _environment(self.copy, self._python, self.directory)
        self._ran = {} if self.arguments else self._known()
        self._root = self.directory
        if not self._ran:
            self._map()
        needed = {t for m in mutants for t in self.tests(m)}
        chosen, total = [], 0.0
        for test in sorted(needed, key=self._cost):
            total += self._cost(test)
            if chosen and total > CHECKED_SECONDS:
                break
            chosen.append(test)
        if chosen:
            self._check(chosen)

    def _known(self) -> Mapping[str, trace.Lines]:
        """The lines each test ran, from the project's own map, when nothing has changed since
        it was built."""
        original = self.copy.original / self.directory.relative_to(self.copy.top)
        try:
            changed = affected.affected(original)
            found = affected.load(original)
        except RecordError:
            return {}
        current = changed.everything is None and not changed.tests
        return found.tests if current and found is not None else {}

    def _map(self) -> None:
        done, said = self._run([*self.arguments, "--xpt-map"], None)
        self._memory = done.memory
        if done.code == _NO_TESTS:
            self._ran = {}
            return
        if done.code != 0 or said is None:
            raise MutateError(_failure(self.name, said, done, self.copy))
        found = affected.load(said.root)
        if found is None:
            raise MutateError(
                "pytest ran without the xpt plugin, which records the lines each test runs. "
                "Install xpt in the project's environment, and unset "
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD."
            )
        self._learn(said)
        self._ran = found.tests

    def _check(self, tests: Sequence[str]) -> None:
        """Run some tests the way a break's are run. They passed once, so a failure means they
        are flaky or lean on other tests."""
        done, said = self._run(["-x"], tests)
        if done.code != 0 or said is None:
            names = _names(said.failed if said else ())
            raise MutateError(
                f"tests that passed failed when run again on their own with no change{names}. "
                "They are flaky or depend on other tests. Fix them first.\n"
                f"{tail(done.output)}"
            )
        if said.original:
            raise MutateError(
                f"the tests import {', '.join(said.original[:_SHOWN])} from the project and not "
                "from its copy, so xpt mutate can't break the code they run. Import the project "
                "through sys.path or an editable install."
            )
        self._memory = max(self._memory, done.memory)
        self._startup = max(done.seconds - sum(said.seconds.values()), 0.0)
        self._learn(said)

    def _learn(self, said: _Said) -> None:
        self._root = said.root
        self._seconds = {**self._seconds, **said.seconds}
        if said.parallel:
            self._alone = ("-n0",)

    def tests(self, mutant: Mutant) -> tuple[str, ...]:
        """The tests that ran the broken lines, the likeliest to notice and the fastest first.
        Code that runs at import is reached by every test that ran a line of its file."""
        file = self.copy.root / mutant.path
        if not file.is_relative_to(self._root):
            return ()
        path = file.relative_to(self._root).as_posix()
        found = [
            t
            for t, ran in self._ran.items()
            if path in ran and (mutant.runs_at_import or ran[path] & mutant.lines)
        ]
        return tuple(sorted(found, key=lambda t: (-self._caught[t], self._cost(t), t)))

    def _cost(self, test: str) -> float:
        return self._seconds.get(test, 0.0)

    def attempt(self, mutant: Mutant) -> Outcome:
        tests = self.tests(mutant)
        expected = self._startup + sum(self._cost(t) for t in tests)
        done, said = self._run(
            ["-x"], tests, timeout=limit(expected), memory=memory_limit(self._memory)
        )
        if done.stopped is not None:
            return "stopped"
        if done.code in (0, _NO_TESTS):
            return "survived"
        self._caught.update(t for t in (said.failed if said else ()) if t in self._ran)
        return "caught"

    def recheck(self) -> tuple[str, ...]:
        if not self._caught:
            return ()
        tests = [t for t, _ in self._caught.most_common()]
        expected = self._startup + sum(self._cost(t) for t in tests)
        done, said = self._run([], tests, timeout=limit(expected))
        if done.code == 0:
            return ()
        return said.failed if said and said.failed else tuple(tests)

    def _run(
        self,
        options: Sequence[str],
        tests: Iterable[str] | None,
        timeout: float | None = None,
        memory: int | None = None,
    ) -> tuple[Finished, _Said | None]:
        settings = self.copy.top.parent / "pytest.json"
        answer = settings.with_suffix(".out.json")
        answer.unlink(missing_ok=True)
        chosen = None if tests is None else [f"{self._root}{os.sep}{t}" for t in tests]
        given = {"tests": chosen, "original": str(self.copy.original)}
        settings.write_text(json.dumps(given), encoding="utf-8")
        plugin = ("-p", "_xpt_mutate", f"--xpt-mutate={settings}")
        extra = () if tests is None else (*self.arguments, *self._alone)
        command = [self._python, "-m", "pytest", *plugin, *extra, *options]
        env = self._env if timeout is None else {**self._env, "PYTHONDONTWRITEBYTECODE": "1"}
        done = run(command, self.directory, env, timeout=timeout, memory=memory)
        return done, _said(answer)


def _said(path: Path) -> _Said | None:
    try:
        data = json_object(json.loads(path.read_text(encoding="utf-8")), "the plugin's answer")
    except (OSError, ValueError):
        return None
    seconds, failed, original = data["seconds"], data["failed"], data["original"]
    if not (isinstance(seconds, dict) and isinstance(failed, list) and isinstance(original, list)):
        raise MutateError(f"xpt's pytest plugin wrote an answer that xpt can't read: {data!r}.")
    return _Said(
        Path(str(data["root"])),
        {str(t): float(s) for t, s in seconds.items()},
        tuple(map(str, failed)),
        tuple(map(str, original)),
        bool(data["parallel"]),
    )


def _failure(name: str, said: _Said | None, done: Finished, copy: Copy) -> str:
    missing = f" The copy has no {', '.join(copy.left_out)}, too large to copy."
    return (
        f"the {name} fail without any break{_names(said.failed if said else ())}, so xpt "
        "can't tell what a break does. Fix them first, or name the tests to run, as in xpt "
        "mutate -- pytest tests/test_one.py. They ran in a temporary copy of the project."
        f"{missing if copy.left_out else ''}\n{tail(done.output)}"
    )


def _names(tests: Sequence[str]) -> str:
    if not tests:
        return ""
    more = f", and {len(tests) - _SHOWN} more" if len(tests) > _SHOWN else ""
    return f" ({', '.join(tests[:_SHOWN])}{more})"


def _interpreter(copy: Copy, directory: Path) -> str:
    """The Python of the project's own environment, and otherwise the one running xpt."""
    if Path(sys.prefix).is_relative_to(copy.original):
        return sys.executable
    around = (directory, *directory.parents)
    for place in (
        copy.original / d.relative_to(copy.top) for d in around if d.is_relative_to(copy.top)
    ):
        for name in ("bin/python", "Scripts/python.exe"):
            if (python := place / ".venv" / name).is_file():
                return str(python)
    return sys.executable


def _environment(copy: Copy, python: str, directory: Path) -> dict[str, str]:
    """Imports that lead into the project lead into its copy: each such entry of the
    interpreter's path goes first on PYTHONPATH, moved to the copy. The interpreter's own
    commands go first on PATH, as in an activated environment."""
    env = environment(PYTHONIOENCODING="utf-8")
    original = copy.original / directory.relative_to(copy.top)
    try:
        asked = subprocess.run(
            [python, "-c", _FIND_IMPORTS],
            cwd=original,
            env=env,
            capture_output=True,
            encoding="utf-8",
            check=True,
        )
        entries = [Path(p) for p in json.loads(asked.stdout)]
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise MutateError(f"can't ask {python} where it imports from: {error}.") from None
    moved: dict[str, None] = {}
    for entry in entries:
        inside = copy.inside(entry.resolve())
        if inside is not None and "site-packages" not in entry.parts and inside.is_dir():
            moved[str(inside)] = None
    given = env.get("PYTHONPATH", "").split(os.pathsep)
    outside = [p for p in given if p and copy.inside(Path(p).resolve()) is None]
    commands = os.pathsep.join([str(Path(python).parent), env.get("PATH", "")])
    return {**env, "PATH": commands, "PYTHONPATH": os.pathsep.join([*moved, str(PLUGIN), *outside])}
