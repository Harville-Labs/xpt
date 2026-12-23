"""Find calls in source text by its brackets, strings, and comments, for any language in
`xpt.languages.table`. It reads tokens, never types, so one scanner serves every language."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from xpt.languages.syntax import Syntax

_IDENT = re.compile(r"[^\W\d][\w$]*|\$[\w$]*")
_NUMBER = re.compile(r"\d[\w.]*")
_RAW_RUST = re.compile(r'(?:b|c)?r(#*)"')
_RUST_CHAR = re.compile(r"b?'(?:\\(?:u\{[^}]*\}|x..|.)|[^\\'\n])'")
_REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[a-z]*")
_BEFORE_REGEX = frozenset({"return", "typeof", "case", "in", "of", "delete", "void", "throw"})
_METHOD = re.compile(r"\s*\(")
_CLOSERS = {"(": ")", "[": "]", "{": "}"}
_TYPE_TEXT = re.compile(r"[\w\s,.\[\]|&?:;\"'{}$*=+-]")
_OPERAND = re.compile(r"[\w$\"'`!~-]")
_JSX_TAG = re.compile(r"<(?:[A-Za-z_$][\w$.:-]*(?=[\s/><])|(?=>))")


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    text: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class Call:
    """One call: `callee` is its dotted name, `scope` the named functions and tests around it,
    and `args` the span of each argument without the space and comments around it."""

    callee: str
    scope: tuple[str, ...]
    start: int
    name: int
    open: int
    end: int
    args: tuple[tuple[int, int], ...]
    ordinal: int


def tokens(text: str, syntax: Syntax) -> Iterator[Token]:
    at, last = 0, None
    while at < len(text):
        if text[at].isspace():
            at += 1
            continue
        kind, end = _token(text, at, syntax, last)
        token = Token(kind, text[at:end], at, end)
        yield token
        if kind != "comment":
            last = token
        at = end


def _token(text: str, at: int, syntax: Syntax, last: Token | None) -> tuple[str, int]:
    if text.startswith("//", at):
        end = text.find("\n", at)
        return "comment", len(text) if end < 0 else end
    if text.startswith("/*", at):
        return "comment", _block_comment(text, at, syntax.nested_comments)
    if syntax.rust_literals:
        if raw := _RAW_RUST.match(text, at):
            end = text.find('"' + raw[1], raw.end())
            return "string", len(text) if end < 0 else end + 1 + len(raw[1])
        if char := _RUST_CHAR.match(text, at):
            return "string", char.end()
    if syntax.regex_literals and _regex_may_start(last) and (found := _REGEX.match(text, at)):
        return "string", found.end()
    if syntax.jsx and _regex_may_start(last) and (end := _jsx(text, at, syntax)):
        return "string", end
    if text[at] == "`" and syntax.templates:
        return "string", _template(text, at, syntax)
    if text[at] in syntax.quotes and (end := _string(text, at, syntax)):
        return "string", end
    for pattern, kind in ((_IDENT, "ident"), (_NUMBER, "number")):
        if found := pattern.match(text, at):
            return kind, found.end()
    return "punct", at + (2 if text.startswith(("=>", "::"), at) else 1)


def _regex_may_start(last: Token | None) -> bool:
    if last is None:
        return True
    if last.kind == "ident":
        return last.text in _BEFORE_REGEX
    return last.kind == "punct" and last.text not in (")", "]", "}", "<")


def _block_comment(text: str, at: int, nested: bool) -> int:
    depth, i = 1, at + 2
    while i < len(text):
        if text.startswith("*/", i):
            depth, i = depth - 1, i + 2
            if depth == 0:
                return i
        elif nested and text.startswith("/*", i):
            depth, i = depth + 1, i + 2
        else:
            i += 1
    return len(text)


def _string(text: str, at: int, syntax: Syntax) -> int | None:
    """The end of the string at `at`, or None for a quote that closes nothing, such as an
    apostrophe in JSX text or a Rust lifetime."""
    quote = text[at]
    raw = quote in syntax.raw_quotes
    i = at + 1
    while i < len(text):
        if text[i] == "\\" and not raw:
            i += 2
        elif text[i] == quote:
            return i + 1
        elif text[i] == "\n" and not raw and not syntax.multiline_strings:
            return None
        else:
            i += 1
    return None


def _template(text: str, at: int, syntax: Syntax) -> int:
    i = at + 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == "`":
            return i + 1
        elif text.startswith("${", i):
            i = _closing_brace(text, i + 2, syntax)
        else:
            i += 1
    return len(text)


def _jsx(text: str, at: int, syntax: Syntax) -> int | None:
    """The end of the JSX element at `at`, or None when there is none. Its text holds quotes
    and slashes that mean nothing, so an element is one token."""
    if not _JSX_TAG.match(text, at):
        return None
    depth, i = 0, at
    while i < len(text):
        if text[i] == "{":
            i = _closing_brace(text, i + 1, syntax)
        elif text.startswith("</", i):
            depth, i = depth - 1, text.find(">", i) + 1
            if depth == 0 or i == 0:
                return i or None
        elif found := _JSX_TAG.match(text, i):
            opened = _jsx_attributes(text, found.end(), syntax)
            if opened is None:
                return None
            i, closed = opened
            depth += not closed
            if depth == 0:
                return i
        else:
            i += 1
    return None


def _jsx_attributes(text: str, at: int, syntax: Syntax) -> tuple[int, bool] | None:
    """The end of the opening tag whose attributes start at `at`, and whether it closes itself."""
    i = at
    while i < len(text):
        if text[i] == "{":
            i = _closing_brace(text, i + 1, syntax)
        elif text[i] in "\"'":
            i = text.find(text[i], i + 1) + 1
            if i == 0:
                return None
        elif text[i] == "<" and (end := _type_arguments(text, i)):
            i = end
        elif text.startswith("/>", i):
            return i + 2, True
        elif text[i] == ">":
            return i + 1, False
        elif text[i] in ",()":
            return None
        else:
            i += 1
    return None


def _closing_brace(text: str, at: int, syntax: Syntax) -> int:
    depth = 1
    for token in tokens(text[at:], syntax):
        if token.kind == "punct" and token.text in "{}":
            depth += 1 if token.text == "{" else -1
            if depth == 0:
                return at + token.end
    return len(text)


@dataclass(slots=True)
class _Open:
    """A bracket that is still open. `callee` is set for a call, and `scope` for a block or
    call that names what is inside it."""

    bracket: str
    start: int
    callee: _Callee | None = None
    indexed: _Callee | None = None
    scope: str | None = None
    receiver: bool = False
    commas: list[int] = field(default_factory=list)
    inside: list[Token] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Callee:
    text: str
    start: int
    name: int


@dataclass(slots=True)
class _Reader:
    """Reads tokens left to right, keeping the open brackets and the name read just before."""

    text: str
    syntax: Syntax
    stack: list[_Open] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    name: _Callee | None = None
    closed: _Callee | None = None
    declared: tuple[str, int] | None = None
    keyword: bool = False
    receiver: bool = False
    joined: bool = False
    skip_to: int = 0

    def read(self) -> list[Call]:
        for token in tokens(self.text, self.syntax):
            if token.start < self.skip_to or token.kind == "comment":
                continue
            for outer in self.stack[-1:]:
                outer.inside.append(token)
            if token.kind == "punct":
                self.punctuation(token)
            elif token.kind == "ident":
                self.identifier(token)
            else:
                self.name = self.closed = None
                self.joined = False
        return _numbered(self.calls)

    def identifier(self, token: Token) -> None:
        if self.keyword or (self.receiver and _METHOD.match(self.text, token.end)):
            self.declared = (token.text, len(self.stack))
        self.keyword, self.receiver = token.text in self.syntax.declares, False
        if self.joined and self.name is not None:
            self.name = _Callee(self.name.text + token.text, self.name.start, token.start)
        else:
            self.name = _Callee(token.text, token.start, token.start)
        self.closed, self.joined = None, False

    def punctuation(self, token: Token) -> None:
        mark, name = token.text, self.name
        after_keyword, self.keyword, self.receiver = self.keyword, False, False
        if mark in _CLOSERS:
            self.open(token, name)
            self.stack[-1].receiver = after_keyword
        elif mark in _CLOSERS.values():
            self.close(token)
        elif mark == "<" and name and (end := self.generic(token)):
            self.skip_to = end
        elif mark in (".", "::") and name and not self.joined:
            if self.text.startswith("<", token.end) and (end := self.generic(token)):
                self.skip_to = end
                return
            self.name = _Callee(name.text + mark, name.start, name.name)
            self.joined = True
        elif mark == "!" and name and self.syntax.macros and not self.joined:
            self.name = _Callee(name.text + mark, name.start, name.name)
        else:
            if mark == "," and self.stack:
                self.stack[-1].commas.append(token.start)
            if mark == ";" and self.declared and self.declared[1] == len(self.stack):
                self.declared = None
            self.name = self.closed = None
            self.joined = False

    def open(self, token: Token, name: _Callee | None) -> None:
        opened = _Open(token.text, token.start)
        macro = name is not None and name.text.endswith("!")
        if name is not None and (token.text == "(" or macro) and not self.joined:
            opened.callee = name
        elif token.text == "(" and self.closed is not None:
            opened.scope = self.titled(self.closed, token)
        if opened.callee is not None:
            opened.scope = self.titled(opened.callee, token)
        if token.text == "{" and self.declared and self.declared[1] == len(self.stack):
            opened.scope, self.declared = self.declared[0], None
        if token.text == "[" and self.syntax.bracket_generics and not self.joined:
            opened.indexed = name
        self.stack.append(opened)
        self.name = self.closed = None
        self.joined = False

    def titled(self, callee: _Callee, token: Token) -> str | None:
        """The title of a `test("title", ...)` or `describe.each(...)("title", ...)` call."""
        if re.split(r"\W", callee.text)[0] not in self.syntax.titled:
            return None
        first = next((t for t in tokens(self.text[token.end :], self.syntax)), None)
        return first.text[1:-1] if first is not None and first.kind == "string" else None

    def close(self, token: Token) -> None:
        self.name = self.closed = None
        self.joined = False
        while self.stack:
            opened = self.stack.pop()
            if _CLOSERS[opened.bracket] == token.text:
                break
        else:
            return
        self.receiver = opened.receiver
        self.name = opened.indexed
        if (callee := opened.callee) is None:
            return
        scope = tuple(o.scope for o in self.stack if o.scope is not None)
        args = _arguments(opened, token)
        self.calls.append(
            Call(callee.text, scope, callee.start, callee.name, opened.start, token.end, args, 0)
        )
        self.closed = callee

    def generic(self, token: Token) -> int | None:
        """Where the type arguments at `<` end, or None when `<` compares two values."""
        at = self.text.index("<", token.start)
        turbofish = token.text == "::"
        if not turbofish and (not self.syntax.generics or self.text[at - 1].isspace()):
            return None
        return _type_arguments(self.text, at)


def _type_arguments(text: str, at: int) -> int | None:
    angles = parens = 0
    i = at
    while i < len(text):
        if text.startswith(("=>", "->"), i):
            i += 2
            continue
        if text.startswith(("&&", "||"), i):
            return None
        char = text[i]
        if char == "(":
            parens += 1
        elif char == ")":
            parens -= 1
            if parens < 0:
                return None
        elif char in "<>":
            angles += 1 if char == "<" else -1
            if angles == 0:
                return None if _OPERAND.match(text, i + 1) else i + 1
        elif not _TYPE_TEXT.match(char):
            return None
        i += 1
    return None


def _arguments(opened: _Open, closing: Token) -> tuple[tuple[int, int], ...]:
    """The span of each argument, from the tokens directly and indirectly inside the call."""
    spans: list[tuple[int, int]] = []
    edges = [opened.start + 1, *(c + 1 for c in opened.commas)]
    ends = [*opened.commas, closing.start]
    starts = [t for t in opened.inside if t.text != ","]
    for low, high in zip(edges, ends, strict=True):
        first = next((t.start for t in starts if low <= t.start < high), None)
        if first is not None:
            spans.append((first, high))
    return tuple(spans)


def _numbered(calls: list[Call]) -> list[Call]:
    """Calls in source order, each with its index among calls to the same name in its scope."""
    seen: dict[tuple[tuple[str, ...], str], int] = {}
    found = []
    for c in sorted(calls, key=lambda c: c.start):
        key = (c.scope, c.callee)
        seen[key] = seen.get(key, -1) + 1
        found.append(Call(c.callee, c.scope, c.start, c.name, c.open, c.end, c.args, seen[key]))
    return found


def calls(text: str, syntax: Syntax) -> list[Call]:
    return [_trimmed(text, c, syntax) for c in _Reader(text, syntax).read()]


def _trimmed(text: str, call: Call, syntax: Syntax) -> Call:
    """The call with each argument's end moved back over trailing space and comments."""
    args = []
    for start, end in call.args:
        last = start
        for token in tokens(text[start:end], syntax):
            if token.kind != "comment":
                last = start + token.end
        args.append((start, last))
    return Call(
        call.callee,
        call.scope,
        call.start,
        call.name,
        call.open,
        call.end,
        tuple(args),
        call.ordinal,
    )
