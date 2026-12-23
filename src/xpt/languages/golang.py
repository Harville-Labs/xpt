"""Print recorded values as Go. The Go package tags each value with its type, such as
`go:[]int` or `go:<example.com/shop shop>.Order`, because a Go literal has to name it."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping

from xpt.languages.layout import Node
from xpt.languages.unwritable import Unwritable
from xpt.value import Bool, Bytes, Dataclass, Dict, Float, Int, Null, Seq, Str, Value

PACKAGE = "github.com/Harville-Labs/xpt/go"
_QUALIFIER = re.compile(r"<([^\s<>]+) (\w+)>\.")
_TYPE = re.compile(r"&?(?:[\w.*]|\[\d*\]|map\[|\]|interface\{\})+")
_IMPORT = re.compile(r'(?:([\w.]+)[ \t]+)?"([^"\n]+)"')
_IMPORTS = re.compile(r"^import\s*(?:\(([^)]*)\)|([^\n(]+))", re.MULTILINE)
_NUMBER = re.compile(r"\w+")

Qualify = Callable[[str, str], str]


def imports(text: str) -> dict[str, str]:
    """The name each imported path is given in a Go file, "" when the import does not say."""
    blocks = [a or b for a, b in _IMPORTS.findall(text)]
    return {path: name for block in blocks for name, path in _IMPORT.findall(block)}


def qualifier(found: Mapping[str, str]) -> Qualify:
    def name(path: str, package: str) -> str:
        if path not in found or found[path] == "_":
            raise Unwritable(f'it needs the package "{path}". Import it and accept again')
        given = found[path] or package
        return "" if given == "." else f"{given}."

    return name


def node(value: Value, qualify: Qualify) -> Node:
    match value:
        case Str(text):
            return Node(quote(text))
        case Bool(flag):
            return Node("true" if flag else "false")
        case Int(number):
            return Node(str(number))
        case Float(text) if text in ("nan", "inf", "-inf"):
            call = {"nan": "NaN()", "inf": "Inf(1)", "-inf": "Inf(-1)"}[text]
            return Node(f"{qualify('math', 'math')}{call}")
        case Float("-0.0"):
            return Node(f"{qualify('math', 'math')}Copysign(0, -1)")
        case Float(text):
            return Node(text)
        case Null():
            return Node("nil")
        case Dataclass(tag, fields) if tag.startswith("go:"):
            return _typed(tag.removeprefix("go:"), fields, qualify)
    raise Unwritable(f"{type(value).__name__} is not a Go value")


def _typed(tag: str, fields: tuple[tuple[str, Value], ...], qualify: Qualify) -> Node:
    name = _QUALIFIER.sub(lambda m: qualify(m[1], m[2]), tag)
    pointer = name.removeprefix("ptr ")
    if not _TYPE.fullmatch(pointer):
        raise Unwritable(f"{name} is not a Go type xpt can write")
    match fields:
        case (("", inner),) if pointer != name:
            made = node(inner, qualify)
            head = f"{qualify(PACKAGE, 'xpt')}Ptr[{pointer}]("
            return Node(head + made.flat() + ")")
        case (("", Seq("list", items)),):
            return Node(f"{name}{{", tuple(("", node(i, qualify)) for i in items), "}")
        case (("", Dict(items)),):
            pairs = tuple((f"{node(k, qualify).flat()}: ", node(v, qualify)) for k, v in items)
            return Node(f"{name}{{", pairs, "}")
        case (("", Bytes(data)),):
            return Node(f"{name.replace('[]uint8', '[]byte')}({_bytes(data)})")
        case (("", Str(text)),) if name.endswith("Time") and "." in name:
            return Node(_time(text, name.removesuffix("Time")))
        case (("", inner),):
            return Node(f"{name}({node(inner, qualify).flat()})")
    set_fields = tuple((f"{f}: ", node(v, qualify)) for f, v in fields if not _zero(v))
    if not all(_NUMBER.fullmatch(f) for f, _ in fields):
        raise Unwritable(f"{name} has a field xpt cannot write")
    return Node(f"{name}{{", set_fields, "}")


def _zero(value: Value) -> bool:
    return value in (Int(0), Float("0.0"), Str(""), Bool(False), Null())


def _time(text: str, package: str) -> str:
    found = re.fullmatch(r"(\d+)-(\d+)-(\d+)T(\d+):(\d+):(\d+)(?:\.(\d{1,9}))?Z", text)
    if found is None:
        raise Unwritable(f"{text!r} is not a UTC time")
    *parts, fraction = found.groups()
    nanoseconds = (fraction or "0").ljust(9, "0")
    numbers = ", ".join(str(int(p)) for p in [*parts, nanoseconds])
    return f"{package}Date({numbers}, {package}UTC)"


def _bytes(data: bytes) -> str:
    if data.isascii() and all(chr(b).isprintable() or b == 10 for b in data):
        return quote(data.decode("ascii"))
    return '"' + "".join(_byte(b) for b in data) + '"'


def _byte(b: int) -> str:
    char = chr(b)
    if char in '"\\' or not (b < 128 and char.isprintable()):
        return f"\\x{b:02x}"
    return char


def quote(text: str) -> str:
    if "\n" in text and "`" not in text and all(c in "\n\t" or c.isprintable() for c in text):
        return f"`{text}`"
    return json.dumps(text, ensure_ascii=False)
