"""Print recorded values as Rust. The crate records the text a value displays or debugs as,
because Rust has no way to list a value's fields, so the only literal is a string."""

from __future__ import annotations

import json

from xpt.languages.unwritable import Unwritable
from xpt.value import Str, Value

INDENT = "    "


def literal(value: Value, indent: str) -> str:
    """A string literal. Text over several lines goes between `r#"` and `"#` on their own
    lines, one level deeper than the closing one, which the crate strips when it compares."""
    if not isinstance(value, Str):
        raise Unwritable("the crate records only text")
    text = value.v
    plain = all(c == "\n" or c.isprintable() or c == "\t" for c in text)
    if "\n" not in text or not plain:
        if text.startswith("\n"):
            raise Unwritable("text that starts with a new line and holds control characters")
        return _escaped(text)
    hashes = "#"
    while f'"{hashes}' in text:
        hashes += "#"
    lines = [f"{indent}{INDENT}{line}" if line else "" for line in text.split("\n")]
    return "\n".join([f'r{hashes}"', *lines, f'{indent}"{hashes}'])


def _escaped(text: str) -> str:
    body = json.dumps(text)[1:-1] if all(ord(c) < 127 for c in text) else None
    if body is None or "\\u" in body or "\\b" in body or "\\f" in body:
        body = "".join(_character(c) for c in text)
    return f'"{body}"'


def _character(c: str) -> str:
    named = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}
    return named.get(c) or (c if c.isprintable() else f"\\u{{{ord(c):x}}}")
