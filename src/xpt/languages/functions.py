"""The functions, types, and tests in a source file, and the lines that hold code, read from its
tokens as `scan` does."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass

from xpt.languages.scan import Token, tokens
from xpt.languages.table import Language

_PARAMETERS = r"\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)"
_NOT_METHODS = r"(?!(?:if|for|while|switch|catch|function|return|with|super|await)\b)"
_NAMES: Mapping[str, tuple[re.Pattern[str], ...]] = {
    "TypeScript": (
        re.compile(r"\bfunction\s*\*?\s*(?P<name>[\w$]+)"),
        re.compile(r"\b(?:class|namespace|module)\s+(?P<name>[\w$]+)"),
        re.compile(r"\b(?:const|let|var)\s+(?P<name>[\w$]+)[^=]*=(?!=)[^;]*(?:=>|\bfunction\b)"),
        re.compile(r"(?:^|\n)\s*(?:[\w]+\s+)*(?P<name>[\w$#]+)\s*[:=][^;=]*(?:=>|\bfunction\b)"),
        re.compile(
            rf"(?:^|\n)\s*(?:(?:public|private|protected|static|async|get|set|override)\s+)*\*?\s*"
            rf"{_NOT_METHODS}(?P<name>[\w$#]+)\s*(?:<[^()]*>)?{_PARAMETERS}\s*(?::[^=]*)?$"
        ),
        re.compile(r"\b(?:describe|suite|test|it)\b[^(]*\(\s*([\"'`])(?P<name>.+?)\1"),
    ),
    "Go": (
        re.compile(
            r"\bfunc\s*(?:\(\s*(?:\w+\s+)?\*?(?P<of>\w+)[^)]*\)\s*)?(?P<name>\w+)\s*(?:\[[^\]]*\])?\("
        ),
    ),
    "Rust": (
        re.compile(r"\b(?:fn|mod|trait)\s+(?P<name>\w+)"),
        re.compile(
            r"\bimpl\b(?:.*\bfor\s+|\s*(?:<.*>\s+)?)(?:&\s*(?:'\w+\s+)?(?:mut\s+)?)?\[?(?:(?:\w+)?::)*(?P<name>\w+)",
            re.DOTALL,
        ),
    ),
}
_JOIN = {"Rust": "::"}
_NO_CODE = frozenset("{}()[];,") | {"else", "=>"}
_TYPE_FOLLOWS: Mapping[str, re.Pattern[str]] = {
    "TypeScript": re.compile(r"(?:[:|&<(,?\[]|(?<!=)=)\s*$"),
    "Go": re.compile(r"\b(?:struct|interface)\s*$"),
}
"""The text before a brace that opens a type or a value, not a block."""


@dataclass(frozen=True, slots=True)
class Named:
    """A named block and its first and last line, counted from 1."""

    name: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class _Open:
    text: str
    name: str | None
    line: int
    header: int
    """Where the text before the bracket starts."""
    literal: bool


@dataclass(frozen=True)
class Outline:
    """`blocks` holds the named blocks, and `code` the column of the first token on each line
    that does more than close a block."""

    blocks: tuple[Named, ...]
    code: Mapping[int, int]

    def at(self, line: int) -> str | None:
        """The name of the innermost block around `line`."""
        around = [b for b in self.blocks if b.start <= line <= b.end]
        return min(around, key=lambda b: b.end - b.start).name if around else None

    def bodies(self) -> frozenset[int]:
        """The lines of code inside named blocks, without the lines that open them."""
        inside = {n for b in self.blocks for n in range(b.start + 1, b.end + 1)}
        return frozenset(inside & set(self.code))


def outline(text: str, language: Language) -> Outline:
    starts = [0, *(m.end() for m in re.finditer("\n", text))]
    blocks: list[Named] = []
    code: dict[int, int] = {}
    stack: list[_Open] = []
    header = 0
    for token in tokens(text, language.syntax):
        if token.kind == "comment":
            continue
        line = bisect_right(starts, token.start)
        _mark(code, token, line, starts)
        if token.kind != "punct":
            continue
        if token.text in "([{":
            before = text[header : token.start]
            follows = _TYPE_FOLLOWS.get(language.name)
            literal = token.text != "{" or bool(follows and follows.search(before))
            name, at = (None, 0) if literal else _name(before, language.name)
            stack.append(
                _Open(token.text, name, bisect_right(starts, header + at), header, literal)
            )
            if token.text == "{":
                header = token.end
        elif token.text in ")]}" and stack:
            closed = stack.pop()
            if closed.name is not None:
                outer = [o.name for o in stack if o.name is not None]
                full = _JOIN.get(language.name, ".").join([*outer, closed.name])
                blocks.append(Named(full, closed.line, line))
            header = closed.header if closed.literal else token.end
        elif token.text == ";" and not (stack and stack[-1].text == "("):
            header = token.end
    return Outline(tuple(blocks), code)


def _mark(code: dict[int, int], token: Token, line: int, starts: list[int]) -> None:
    if token.text in _NO_CODE:
        return
    code.setdefault(line, token.start - starts[line - 1] + 1)
    for n in range(line + 1, line + 1 + token.text.count("\n")):
        code.setdefault(n, 1)


def _name(before: str, language: str) -> tuple[str | None, int]:
    """The name `before` gives the block after it, and where in the text that name is."""
    found = [m for pattern in _NAMES[language] for m in pattern.finditer(before)]
    if not found:
        return None, 0
    last = max(found, key=lambda m: m.start("name"))
    of = last.groupdict().get("of")
    return f"{of}.{last['name']}" if of else last["name"], last.start("name")
