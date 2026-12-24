"""The breaks worth making in TypeScript, Go, and Rust source, found in its tokens. There are
no types here, so it keeps to breaks that a formatter's spacing makes certain, and a break that
doesn't compile is thrown away when its tests run."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field

from xpt.languages.scan import Token, tokens
from xpt.languages.table import Language
from xpt.mutation.mutant import REMOVED, Kind, Mutant, shown

_BOUNDARIES = {"<": "<=", "<=": "<", ">": ">=", ">=": ">"}
_EQUALITY = {"==": "!=", "!=": "==", "===": "!==", "!==": "==="}
_LOGIC = {"&&": "||", "||": "&&"}
_MATH = {"+": "-", "-": "+", "*": "/", "/": "*", "%": "*", "+=": "-=", "-=": "+="}
_OPERATORS = _BOUNDARIES | _EQUALITY | _LOGIC | _MATH
_OPERATOR_CHARACTERS = frozenset("<>=!&|+-*/%")
_CLOSES = {"(": ")", "[": "]", "{": "}"}
_ENDS_VALUE = frozenset({")", "]", "}"})
_LOGS = re.compile(
    r"(?:console|log|logger|slog|tracing)\b.*|(?:trace|debug|info|warn|error|eprintln|dbg)!"
    r"|(?:.*\.)?(?:[cC]lose|[fF]lush|Lock|Unlock|RLock|RUnlock|Helper)"
)
_GO_ERROR = re.compile(r"\b(?:errors\.New|fmt\.Errorf|\w*[eE]rr\w*)")
_KEYWORDS = frozenset(
    "if for while switch match return throw function func fn let const var type import export "
    "class struct enum impl trait use mod pub else case default defer go loop super".split()
)


def mutants(
    path: str, source: bytes, language: Language, lines: Collection[int] | None
) -> list[Mutant]:
    """The breaks on `lines`, or on every line for None, in source order."""
    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        return []
    found = [t for t in tokens(text, language.syntax) if t.kind != "comment"]
    reader = _Reader(path, text, language.name, lines, found)
    reader.read()
    return sorted(reader.found, key=lambda m: (m.line, m.start))


@dataclass(slots=True)
class _Reader:
    path: str
    text: str
    language: str
    wanted: Collection[int] | None
    tokens: list[Token]
    found: list[Mutant] = field(default_factory=list)
    partner: dict[int, int] = field(default_factory=dict)
    inside: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        stack: list[int] = []
        for i, token in enumerate(self.tokens):
            if token.kind == "punct" and token.text in _ENDS_VALUE:
                while stack and _CLOSES[self.tokens[stack[-1]].text] != token.text:
                    stack.pop()
                if stack:
                    self.partner[stack.pop()] = i
            self.inside.append(self.tokens[stack[-1]].text if stack else "")
            if token.kind == "punct" and token.text in _CLOSES:
                stack.append(i)

    def read(self) -> None:
        i = 0
        while i < len(self.tokens):
            if (past := self.tests(i)) is not None:
                i = past
                continue
            token = self.tokens[i]
            if token.kind == "punct" and token.text in _OPERATOR_CHARACTERS:
                i = self.operator(i)
                continue
            if token.kind == "ident":
                if self.starts_statement(i) and (past := self.statement(i)) is not None:
                    i = past
                    continue
                self.word(i)
            i += 1

    def tests(self, i: int) -> int | None:
        """The token past a Rust `#[cfg(test)]` or `#[test]` item at `i`."""
        if self.language != "Rust" or self.tokens[i].text != "#":
            return None
        end = self.partner.get(i + 1)
        if end is None:
            return None
        mark = [t.text for t in self.tokens[i + 2 : end]]
        if mark[:1] == ["derive"] or mark not in (["test"], ["cfg", "(", "test", ")"]):
            return end + 1
        for j in range(end + 1, len(self.tokens)):
            if self.tokens[j].text == ";":
                return j + 1
            if self.tokens[j].text == "{":
                return self.partner.get(j, j) + 1
        return None

    def operator(self, i: int) -> int:
        """Flip the operator that starts at token `i`. Returns the token after it."""
        end = i + 1
        while (
            end < len(self.tokens)
            and self.tokens[end].text in _OPERATOR_CHARACTERS
            and self.tokens[end].start == self.tokens[end - 1].end
        ):
            end += 1
        start, stop = self.tokens[i].start, self.tokens[end - 1].end
        symbol = self.text[start:stop]
        if i == 0 or end >= len(self.tokens):
            return end
        before, after = self.tokens[i - 1], self.tokens[end]
        value_before = before.kind != "punct" or before.text in _ENDS_VALUE
        spaced = before.end < start and stop < after.start
        if symbol == "!" and not (value_before and before.text not in _KEYWORDS):
            if after.start == stop and not self.joined(start):
                advice = f"check a result with `{after.text}` true and one with it false"
                self.add("condition", start, stop, "", advice)
        elif symbol in _OPERATORS and spaced and value_before and before.text not in _KEYWORDS:
            self.binary(symbol, start, stop, before, after)
        return end

    def binary(self, symbol: str, start: int, stop: int, before: Token, after: Token) -> None:
        new = _OPERATORS[symbol]
        if symbol in _BOUNDARIES:
            advice = "add a case where both sides of this comparison are equal"
            self.add("comparison", start, stop, new, advice)
        elif symbol in _EQUALITY:
            if self.joined(start):
                return
            advice = "check a result with this comparison true and one with it false"
            self.add("comparison", start, stop, new, advice)
        elif symbol in _LOGIC:
            advice = f"add a case where only one side of this `{symbol}` is true"
            self.add("logic", start, stop, new, advice)
        elif "string" not in (before.kind, after.kind) and not (
            self.language == "Rust" and after.text[:1].isupper()
        ):
            self.add("math", start, stop, new, "check a result that depends on this arithmetic")

    def joined(self, at: int) -> bool:
        """Whether the line has an `&&` or `||`. A test that notices that operator swapped also
        notices an operand turned around."""
        end = self.text.find("\n", at)
        line = self.text[self.text.rfind("\n", 0, at) + 1 : end if end >= 0 else None]
        return " && " in line or " || " in line

    def word(self, i: int) -> None:
        token = self.tokens[i]
        if token.text in ("true", "false"):
            before = self.tokens[i - 1].text if i else ""
            after = self.tokens[i + 1].text if i + 1 < len(self.tokens) else ""
            if before in ("|", "<", ".") or after in ("|", ":", ">"):
                return
            new = "false" if token.text == "true" else "true"
            advice = f"add a case whose result differs when `{token.text}` here is `{new}`"
            self.add("constant", token.start, token.end, new, advice)

    def starts_statement(self, i: int) -> bool:
        if self.inside[i] not in ("", "{"):
            return False
        line = self.text.rfind("\n", 0, self.tokens[i].start) + 1
        if self.text[line : self.tokens[i].start].strip():
            return False
        before = self.tokens[i - 1] if i else None
        return before is None or before.kind != "punct" or before.text in "{};)"

    def statement(self, i: int) -> int | None:
        """Remove or empty the statement at `i`. Returns the token after it when nothing in it
        is worth another break."""
        first = self.tokens[i]
        if first.text == "return":
            return self.returned(i)
        if first.text == "throw" and self.language == "TypeScript":
            end = self.ends(i + 1)
            advice = "add a case that must throw here, and check the error"
            self.add("raise", first.start, self.tokens[end].end, "", advice)
            return end + 1
        end = self.call(i)
        if end is None:
            return None
        name = self.text[first.start : self.tokens[self.opening(i)].start]
        if _LOGS.fullmatch(name):
            return end + 1
        stop = self.tokens[end].end
        if self.language == "Rust" and self.next(end) != ";":
            return None
        panics = name in ("panic", "panic!", "bail!")
        kind: Kind = "raise" if panics else "call"
        advice = (
            "add a case that must fail here"
            if panics
            else f"check what `{' '.join(name.split())}(...)` changes"
        )
        self.remove(kind, first.start, stop, advice)
        return None

    def remove(self, kind: Kind, start: int, stop: int, advice: str) -> None:
        """Take a statement out. Go and Rust refuse a name that is left unused, so there it
        stays in a branch that never runs."""
        if self.language == "TypeScript":
            self.add(kind, start, stop, "", advice)
            return
        end = ";" if self.language == "Rust" else ""
        new = f"if false {{ {self.text[start:stop]}{end} }}"
        self.add(kind, start, stop, new, advice, removed=True)

    def opening(self, i: int) -> int:
        while self.tokens[i].text != "(":
            i += 1
        return i

    def call(self, i: int) -> int | None:
        """The last token of the call that is the whole statement at `i`."""
        if self.tokens[i].text in _KEYWORDS:
            return None
        called, at = False, i
        while at < len(self.tokens):
            token = self.tokens[at]
            if token.text in ("(", "["):
                closing = self.partner.get(at)
                if closing is None:
                    return None
                called, at = token.text == "(", closing + 1
            elif token.kind == "ident" and (at == i or self.tokens[at - 1].text in (".", "::")):
                called, at = False, at + 1
            elif token.text in (".", "::", "?", "!"):
                at += 1
            elif token.kind == "ident" and self.tokens[at - 1].text == "await":
                at += 1
            else:
                break
        if not called or self.tokens[at - 1].text != ")":
            return None
        follows = self.tokens[at] if at < len(self.tokens) else None
        new_line = (
            follows is not None and "\n" in self.text[self.tokens[at - 1].end : follows.start]
        )
        ends = follows is None or follows.text in (";", "}")
        return at - 1 if ends or (new_line and follows and follows.kind == "ident") else None

    def next(self, i: int) -> str:
        return self.tokens[i + 1].text if i + 1 < len(self.tokens) else ""

    def ends(self, i: int) -> int:
        """The last token of the expression that starts at `i`: up to `;`, the block's end, or
        in a language without `;` a new line outside brackets."""
        at = i
        while at < len(self.tokens):
            if self.tokens[at].text in _CLOSES and self.tokens[at].kind == "punct":
                at = self.partner.get(at, at)
            follows = self.tokens[at + 1] if at + 1 < len(self.tokens) else None
            if follows is None or follows.text in (";", "}"):
                return at
            gap = self.text[self.tokens[at].end : follows.start]
            if self.language == "Go" and "\n" in gap:
                return at
            if "\n" in gap and follows.kind == "ident" and self.tokens[at].kind != "punct":
                return at
            at += 1
        return len(self.tokens) - 1

    def returned(self, i: int) -> int | None:
        if i + 1 >= len(self.tokens) or self.next(i) in (";", "}"):
            return i + 1
        end = self.ends(i + 1)
        start, stop = self.tokens[i + 1].start, self.tokens[end].end
        value = self.text[start:stop]
        advice = "check the value returned here"
        if self.language == "TypeScript":
            decides = any(self.flips(i + 1, end))
            if not decides and value not in ("undefined", "null", "true", "false"):
                self.add("return", start, stop, "undefined", advice)
        elif self.language == "Go":
            last = value.rpartition(",")[2].strip()
            if last != "nil" and _GO_ERROR.match(last):
                statement = self.tokens[i].start
                self.remove("raise", statement, stop, "add a case that must return this error")
        elif value.startswith("Err("):
            advice = "add a case that must return this error"
            self.remove("raise", self.tokens[i].start, stop, advice)
        return None

    def flips(self, i: int, end: int) -> Iterator[bool]:
        for token, after in zip(self.tokens[i:end], self.tokens[i + 1 : end + 1], strict=False):
            joined = token.text + (after.text if after.start == token.end else "")
            yield joined in _LOGIC or joined in _EQUALITY or token.text in ("<", ">", "!")

    def add(
        self, kind: Kind, start: int, stop: int, new: str, advice: str, *, removed: bool = False
    ) -> None:
        first = self.text.count("\n", 0, start) + 1
        last = self.text.count("\n", 0, stop) + 1
        touched = frozenset(range(first, last + 1))
        if self.wanted is not None and not any(n in self.wanted for n in touched):
            return
        source = self.text.encode()
        a, b = len(self.text[:start].encode()), len(self.text[:stop].encode())
        before, after = shown(source, a, b, b"" if removed else new.encode())
        self.found.append(Mutant(
            self.path,
            first,
            None,
            kind,
            a,
            b,
            new.encode(),
            frozenset({first}),
            before,
            REMOVED if after in ("", ";") else after,
            advice,
        ))
