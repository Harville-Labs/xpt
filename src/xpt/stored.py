"""Expected values kept in their own files, for `expect(actual, expect.file("rows.json"))`."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from xpt.unsupported import UnsupportedValue
from xpt.value import Bytes, Str, Value, from_json, to_plain_json


@dataclass(frozen=True, slots=True)
class File:
    """What `expect.file(...)` returns: a path relative to the calling file's directory.

    A `.json` file holds any value xpt can record. Any other file holds text or bytes as is.
    """

    path: str

    def beside(self, source: str) -> Path:
        return Path(source).parent / self.path


def file(path: str) -> File:
    """Keep the expected value in the file at `path`, beside the file that calls expect()."""
    if not isinstance(path, str) or not path:
        raise TypeError(f"expect.file() takes a relative path such as 'rows.json', got {path!r}.")
    if PurePosixPath(path).is_absolute() or PureWindowsPath(path).anchor:
        raise ValueError(f"expect.file() takes a path relative to the test file, got {path!r}.")
    return File(path)


def read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def sha(data: bytes | None) -> str:
    return "" if data is None else hashlib.sha256(data).hexdigest()


def decode(path: Path, data: bytes, actual: Value) -> Value:
    if path.suffix != ".json":
        return Bytes(data) if isinstance(actual, Bytes) else Str(data.decode("utf-8", "replace"))
    try:
        return from_json(json.loads(data))
    except ValueError as error:
        raise ValueError(
            f"{path.as_posix()} does not hold a value xpt can read: {error}. "
            "Delete it and accept the value again."
        ) from None


def encode(name: str, value: Value) -> bytes:
    if name.endswith(".json"):
        text = json.dumps(to_plain_json(value), ensure_ascii=False, allow_nan=False, indent=2)
        return f"{text}\n".encode()
    match value:
        case Str(text):
            return text.encode("utf-8")
        case Bytes(data):
            return data
    raise UnsupportedValue(
        (),
        f"goes in {name}, which holds text or bytes",
        "Name the file .json to keep any other value.",
    )
