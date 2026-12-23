from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class Syntax:
    """What the scanner needs to know to skip a language's strings and comments and to name
    the functions and tests around a call."""

    quotes: str = "\"'"
    raw_quotes: str = ""
    multiline_strings: bool = False
    templates: bool = False
    regex_literals: bool = False
    rust_literals: bool = False
    nested_comments: bool = False
    jsx: bool = False
    generics: bool = False
    bracket_generics: bool = False
    macros: bool = False
    declares: frozenset[str] = frozenset()
    titled: frozenset[str] = frozenset()


TYPESCRIPT = Syntax(
    templates=True,
    regex_literals=True,
    generics=True,
    declares=frozenset({"function"}),
    titled=frozenset({"describe", "suite", "test", "it"}),
)
TSX = replace(TYPESCRIPT, jsx=True)
GO = Syntax(quotes="\"'`", raw_quotes="`", bracket_generics=True, declares=frozenset({"func"}))
RUST = Syntax(
    quotes='"',
    multiline_strings=True,
    rust_literals=True,
    nested_comments=True,
    generics=True,
    macros=True,
    declares=frozenset({"fn", "mod"}),
)
