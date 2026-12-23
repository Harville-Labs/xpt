"""The languages besides Python whose tests xpt can review and accept."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from xpt.languages import golang, rust, typescript
from xpt.languages.layout import render
from xpt.languages.syntax import GO, RUST, TSX, TYPESCRIPT, Syntax
from xpt.source import one_line
from xpt.value import Value

Column = Literal["utf-16", "characters", "none"]

Write = Callable[[Value, str, str, str, int], str]
"""(value, file text, indentation, one level of it, column) -> source text."""


@dataclass(frozen=True, slots=True)
class Language:
    """`expected` is the index of the expected argument. `column` is the unit of a recorded
    column. `callees` narrows a line without a column to the calls that record. `flat` prints
    a value on one line for reports. `file_call` is the call that keeps a value in a file.
    `formatter` formats a file from stdin to stdout with no configuration."""

    name: str
    extensions: frozenset[str]
    syntax: Syntax
    expected: int
    column: Column
    write: Write
    flat: Callable[[Value], str]
    file_call: str
    callees: frozenset[str] = frozenset()
    formatter: tuple[str, ...] = ()


def _write_typescript(value: Value, text: str, indent: str, unit: str, column: int) -> str:
    return render(typescript.node(value), indent, unit, column)


def _write_go(value: Value, text: str, indent: str, unit: str, column: int) -> str:
    qualify = golang.qualifier(golang.imports(text))
    return render(golang.node(value, qualify), indent, "\t", column)


def _write_rust(value: Value, text: str, indent: str, unit: str, column: int) -> str:
    return rust.literal(value, indent)


_TYPESCRIPT = tuple(
    Language(
        "TypeScript",
        frozenset(extensions),
        syntax,
        1,
        "utf-16",
        _write_typescript,
        lambda value: typescript.node(value).flat(),
        "expect.file",
    )
    for extensions, syntax in (
        ((".ts", ".mts", ".cts"), TYPESCRIPT),
        ((".tsx", ".js", ".jsx", ".mjs", ".cjs"), TSX),
    )
)
LANGUAGES = (
    *_TYPESCRIPT,
    Language(
        "Go",
        frozenset({".go"}),
        GO,
        2,
        "none",
        _write_go,
        lambda value: golang.node(value, lambda path, package: f"{package}.").flat(),
        "xpt.ExpectFile",
        frozenset({"Expect", "ExpectFile"}),
        ("gofmt",),
    ),
    Language(
        "Rust",
        frozenset({".rs"}),
        RUST,
        1,
        "characters",
        _write_rust,
        one_line,
        "expect_file!",
    ),
)

_BY_EXTENSION = {e: language for language in LANGUAGES for e in language.extensions}


def for_path(path: str) -> Language | None:
    return _BY_EXTENSION.get(PurePosixPath(path).suffix)
