"""What a source file can reach at run time that its imports don't show, read from its text.

A test that starts a process can run any program built from the repository, and a test that
lists directories can read any file in it. Both count as reached by every change.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath

from xpt import sources

HARMLESS = r"(?:git|ls|cat|echo|sleep|true|false|which|ps|kill|tar|uname|stty|tput|open)"
"""Programs that never run the repository's own code."""

_KNOWN = re.compile(rf"\(\s*(?:[\w.()]+\s*,\s*)?\[?\s*[\"'`]{HARMLESS}(?:\s[^&|;`$\"'\n]*)?[\"'`]")
_CONFIGURATION = frozenset({".toml", ".json", ".jsonc", ".ini", ".cfg", ".mod", ".work", ".yaml"})
_LOCKS = re.compile(r"lock|\.sum$")
_TEST_DIRECTORIES = frozenset({"test", "tests", "__tests__", "spec", "e2e"})


@dataclass(frozen=True)
class Escapes:
    """How a language starts processes and lists directories. `starts` matches any mention, and
    `calls` the calls whose first argument names the program."""

    extensions: frozenset[str]
    starts: re.Pattern[str]
    calls: re.Pattern[str]
    lists: re.Pattern[str]


SCRIPTS = frozenset({".ts", ".mts", ".cts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
COMPONENTS = frozenset({".svelte", ".vue", ".astro"})

PYTHON = Escapes(
    frozenset({".py"}),
    re.compile(
        r"\bsubprocess\b|\bPopen\b|\bos\.(?:system|exec|spawn|popen)|create_subprocess"
        r"|\bpexpect\b|\bpytester\b|\btestcontainers\b"
    ),
    re.compile(r"\bsubprocess\.\w+(?=\()|\bPopen(?=\()"),
    re.compile(r"\b(?:os\.walk|listdir|scandir|r?glob|iterdir)\b"),
)
TYPESCRIPT = Escapes(
    SCRIPTS | COMPONENTS,
    re.compile(
        r"\bchild_process\b|\bexeca\b|\bBun\.(?:spawn|\$)|\bfrom\s*[\"'](?:zx|bun)[\"']|\$`"
        r"|\bcross-spawn\b|\btinyexec\b|\bnano-spawn\b|\bDeno\.Command\b"
    ),
    re.compile(r"\b(?:spawn|exec|execFile)(?:Sync)?(?=\()|\bexeca(?:Sync)?(?=\()"),
    re.compile(r"\breaddir|\w*glob\w*\(|\bfdir\b"),
)
GO = Escapes(
    frozenset({".go"}),
    re.compile(r"\bexec\.Command|\bsyscall\.(?:Exec|ForkExec)\b|\bStartProcess\b"),
    re.compile(r"\bexec\.Command(?:Context)?(?=\()"),
    re.compile(
        r"\bfilepath\.(?:Walk|WalkDir|Glob)\b|\bReadDir\b|\bos\.DirFS\b|\bfs\.(?:WalkDir|Glob)\b"
        r"|\bpackages\.Load\b|\bparser\.ParseDir\b"
    ),
)
RUST = Escapes(
    frozenset({".rs"}),
    re.compile(
        r"\bCommand::(?:new|cargo_bin)\b|\bprocess::Command\b|\bcargo_bin\b|\bassert_cmd\b"
        r"|\bescargot\b|\btrycmd\b|\bsnapbox\b|\bxshell\b|\bduct::|\bportable_pty\b|\btrybuild\b"
    ),
    re.compile(r"\bCommand::new(?=\()"),
    re.compile(r"\bread_dir\b|\bWalkDir\b|\bglob\("),
)

BY_RUNNER: Mapping[str, Escapes] = {
    "pytest": PYTHON,
    "vitest": TYPESCRIPT,
    "bun": TYPESCRIPT,
    "go": GO,
    "cargo": RUST,
}


def is_test(path: str, text: str) -> bool:
    """Whether a file holds tests or helps them, so a directory it lists can be the source."""
    pure = PurePosixPath(path)
    if _TEST_DIRECTORIES & set(pure.parts[:-1]) or re.search(
        r"(?:^|[._-])(?:test|spec)", pure.name
    ):
        return True
    return pure.name == "conftest.py" or (pure.suffix == ".rs" and "#[cfg(test)]" in text)


@dataclass(frozen=True)
class Sources:
    """The text of a project's source files, by path relative to the repository."""

    escapes: Escapes
    texts: Mapping[str, str]
    configuration: Mapping[str, str]

    @cached_property
    def always(self) -> dict[str, str]:
        """The files that can reach any change, and how."""
        found = {}
        for path, text in self.texts.items():
            if self._starts(text):
                found[path] = "starts processes"
            elif self.escapes.lists.search(text) and is_test(path, text):
                found[path] = "lists directories"
        return found

    def _starts(self, text: str) -> bool:
        if not self.escapes.starts.search(text):
            return False
        calls = list(self.escapes.calls.finditer(text))
        return not calls or not all(_KNOWN.match(text, c.end()) for c in calls)

    def naming(self, names: Iterable[str]) -> Iterator[tuple[str, str]]:
        """The source files that hold one of `names` in a string, each with the name."""
        for name in names:
            stem, dot, _ = name.rpartition(".")
            word = rf"{re.escape(stem)}\.\w+" if dot and stem else re.escape(name)
            inside = re.compile(rf"[\"'`/]{word}[\"'`/]")
            yield from ((path, name) for path, text in self.texts.items() if inside.search(text))

    def configured(self, name: str, *, outside: bool) -> str | None:
        """The configuration file that names `name`, such as a relative dependency. A name
        `outside` the project is only reached by going up first, as in `../name`."""
        before = r"\.\./(?:[^\s\"']*/)?" if outside else r"(?:^|[\s\"'/=:(\[,])"
        inside = re.compile(rf"{before}{re.escape(name)}(?:$|[\s\"'/,)\]])", re.MULTILINE)
        return next((p for p, text in self.configuration.items() if inside.search(text)), None)


def read(root: Path, directory: Path, escapes: Escapes) -> Sources:
    texts: dict[str, str] = {}
    configuration: dict[str, str] = {}
    for current, dirs, files in os.walk(directory):
        here = Path(current)
        dirs[:] = sorted(d for d in dirs if _holds_source(here / d))
        for name in sorted(files):
            suffix = PurePosixPath(name).suffix
            relative = (here / name).relative_to(root).as_posix()
            if suffix in escapes.extensions:
                texts[relative] = _text(here / name)
            elif here == directory and suffix in _CONFIGURATION and not _LOCKS.search(name):
                configuration[relative] = _text(here / name)
    return Sources(escapes, texts, configuration)


def _holds_source(directory: Path) -> bool:
    return sources.searched(directory) and not (directory / "CACHEDIR.TAG").is_file()


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
