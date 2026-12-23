"""Print recorded values as TypeScript. The `xpt` npm package writes the `js:` tags."""

from __future__ import annotations

import json
import re

from xpt.languages.layout import Node
from xpt.languages.unwritable import Unwritable
from xpt.value import Bool, Bytes, Dataclass, Dict, Float, Int, Null, Ref, Seq, Set, Str, Value

_NAME = re.compile(r"[A-Za-z_$][\w$]*", re.ASCII)
_DIGITS = re.compile(r"-?\d+")
_FLAGS = re.compile(r"[a-z]*")
_ERRORS = ("Error", "TypeError", "RangeError", "SyntaxError", "ReferenceError", "EvalError")
_ARRAYS = re.compile(r"(?:Big)?(?:Uint|Int|Float)(?:8|16|32|64)(?:Clamped)?Array")


def node(value: Value) -> Node:
    match value:
        case Str(text):
            return Node(quote(text))
        case Bool(flag):
            return Node("true" if flag else "false")
        case Int(number):
            return Node(str(number))
        case Float("nan"):
            return Node("Number.NaN")
        case Float("inf"):
            return Node("Number.POSITIVE_INFINITY")
        case Float("-inf"):
            return Node("Number.NEGATIVE_INFINITY")
        case Float(text):
            return Node(text)
        case Null():
            return Node("null")
        case Bytes():
            raise Unwritable("bytes have no TypeScript literal")
        case Seq("list", items):
            return Node("[", tuple(("", node(i)) for i in items), "]")
        case Set("set", items):
            return _wrap("new Set(", Node("[", tuple(("", node(i)) for i in items), "]"))
        case Dict(items):
            if not all(isinstance(k, Str) for k, _ in items):
                raise Unwritable("an object whose keys are not strings")
            return Node("{", tuple((_key(k), node(v)) for k, v in items), "}", space=" ")
        case Ref("js:undefined"):
            return Node("undefined")
        case Dataclass(tag, fields) if tag.startswith("js:"):
            return _tagged(tag.removeprefix("js:"), dict(fields))
    raise Unwritable(f"{type(value).__name__} is not a TypeScript value")


def _tagged(name: str, fields: dict[str, Value]) -> Node:
    match name, fields.get(""):
        case "number", Str("-0"):
            return Node("-0")
        case "bigint", Str(text) if _DIGITS.fullmatch(text):
            return Node(f"{text}n")
        case "Date", Str(text):
            return Node(f"new Date({quote(text)})")
        case "RegExp", Str(source):
            flags = fields.get("flags", Str(""))
            if isinstance(flags, Str) and _FLAGS.fullmatch(flags.v):
                args = quote(source) + (f", {quote(flags.v)}" if flags.v else "")
                return Node(f"new RegExp({args})")
        case "Map", Dict(items):
            pairs = tuple(("", Node("[", (("", node(k)), ("", node(v))), "]")) for k, v in items)
            return _wrap("new Map(", Node("[", pairs, "]"))
        case _, Str(message) if name in _ERRORS:
            return Node(f"new {name}({quote(message)})")
        case _, Seq("list", items) if _ARRAYS.fullmatch(name):
            return _wrap(f"new {name}(", Node("[", tuple(("", node(i)) for i in items), "]"))
    raise Unwritable(f"js:{name} is not a value xpt can write")


def _wrap(head: str, inner: Node) -> Node:
    """`new Map([...])`, keeping both brackets on one line when the items split."""
    if not inner.children:
        return Node(f"{head})")
    return Node(head + inner.head, inner.children, inner.tail + ")")


def _key(key: Value) -> str:
    text = key.v if isinstance(key, Str) else ""
    if text == "__proto__":
        return '["__proto__"]: '
    return f"{text if _NAME.fullmatch(text) else quote(text)}: "


def quote(text: str) -> str:
    if "\n" in text and "\r" not in text and all(c == "\n" or c.isprintable() for c in text):
        escaped = text.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${")
        return f"`{escaped}`"
    return (
        json.dumps(text, ensure_ascii=False)
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
