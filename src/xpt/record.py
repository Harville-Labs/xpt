from __future__ import annotations

import atexit
import hashlib
import json
import os
import re
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from types import CodeType
from typing import Literal, TextIO, TypeVar, cast

from xpt import sources
from xpt.languages.locate import locate
from xpt.options import PLAIN, Options, options
from xpt.site import CallSite, Unlocatable, relative_path
from xpt.stored import sha
from xpt.value import Value, canonical, from_json, to_json

Status = Literal["missing", "mismatch", "unsupported", "returned", "passed"]
"""`passed` is recorded only for a call that also failed for another case."""

SCHEMA_VERSION = 1
MAX_RECORD_BYTES = 1_000_000
MAX_STORED_BYTES = 16_000_000
KEEP_RUNS = 5
DIRECTORY = ".xpt"
SOURCE = "source"
COPIES = "sources"
RUN_DIRECTORY = "XPT_RUN_DIR"

_STATUSES: tuple[Status, ...] = ("missing", "mismatch", "unsupported", "returned", "passed")
_RUN_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{4}")
_SHA = re.compile(r"[0-9a-f]{64}")
_COPY = re.compile(r"[\w-]+")

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Observation:
    run: str
    test: str
    site: CallSite | Unlocatable
    status: Status
    expected: Value | None
    actual: Value | None
    detail: str
    options: Options = PLAIN
    key: Value | None = None


@dataclass(slots=True)
class Observed:
    """The first pass of one call, as its test and expected value, and its first mismatch."""

    passed: tuple[str, Callable[[], Value]] | None = None
    failed: Observation | None = None


class RecordError(ValueError):
    pass


def new_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{secrets.token_hex(2)}"


def run_id(text: str) -> str:
    if not _RUN_ID.fullmatch(text):
        raise RecordError(f"{text!r} is not a run id. Run ids look like 20260101T120000-ab12.")
    return text


@dataclass(frozen=True, slots=True)
class Environment:
    record: bool
    worker: str
    report: str | None
    shared: tuple[Path, str] | None


def environment() -> Environment:
    """Every environment variable xpt reads."""
    return Environment(
        record=not os.environ.get("XPT_NO_RECORD"),
        worker=os.environ.get("PYTEST_XDIST_WORKER") or "main",
        report=os.environ.get("XPT_REPORT") or None,
        shared=_shared_run(os.environ.get(RUN_DIRECTORY)),
    )


def _shared_run(directory: str | None) -> tuple[Path, str] | None:
    """The root and id of the run `xpt test` started, from its `<root>/.xpt/runs/<id>`."""
    if not directory:
        return None
    path = Path(directory)
    return path.parents[2], run_id(path.name)


_XDIST_GROUP = re.compile(r"@[^\[\]@/:]+$")


def base_nodeid(nodeid: str) -> str:
    """`nodeid` without the `@group` suffix pytest-xdist's `--dist loadgroup` adds on some
    pytest versions, so ids match a run without xdist and pytest can rerun them."""
    return _XDIST_GROUP.sub("", nodeid)


@dataclass(slots=True)
class Recorder:
    """Appends this process's failed observations to `.xpt/runs/<run>/<worker>.jsonl`.

    `managed` means a driver, such as the pytest plugin, calls `finish()` at session end.
    An unmanaged recorder registers `finish()` with atexit on its first write.
    """

    root: Path
    run: str
    worker: str
    enabled: bool
    managed: bool = False
    test: str | None = None
    tests: set[str] = field(default_factory=set, repr=False)
    calls: dict[tuple[CodeType, int, str], Observed] = field(default_factory=dict, repr=False)
    _file: TextIO | None = field(default=None, repr=False)

    @classmethod
    def from_environment(cls) -> Recorder:
        env = environment()
        root, run = env.shared or (Path.cwd(), new_run_id())
        return cls(root, run, env.worker, env.record)

    def configure(self, root: Path, run: str, worker: str, *, record: bool) -> None:
        self._close()
        self.root, self.run, self.worker = root, run, worker
        self.enabled = record and environment().record
        self.managed = True
        self.test = None
        self.tests = set()
        self.calls = {}

    def record(self, observation: Observation) -> None:
        if not self.enabled:
            return
        self.tests.add(observation.test)
        line = _encode(observation)
        size = len(line.encode("utf-8"))
        site = observation.site
        stored = isinstance(site, CallSite) and site.file
        if size > (MAX_STORED_BYTES if stored else MAX_RECORD_BYTES):
            line = _encode(_without_values(observation, size))
        file = self._file or self._open()
        file.write(line + "\n")
        file.flush()

    def finish(self, *, source: bool = False) -> None:
        """Close the file and make the run the latest. `source` also stores the project's
        source digest with the run, which `xpt.flaky` compares between runs."""
        self._close()
        directory = self.root / DIRECTORY
        if not self.enabled or not directory.is_dir():
            return
        run_dir = directory / "runs" / self.run
        if source and run_dir.is_dir():
            _write(run_dir / SOURCE, sources.digest(self.root) + "\n")
        temp = directory / f"latest.{self.run}.tmp"
        temp.write_text(self.run, encoding="utf-8")
        os.replace(temp, directory / "latest")
        for old in run_ids(self.root)[:-KEEP_RUNS]:
            shutil.rmtree(directory / "runs" / old, ignore_errors=True)

    def _open(self) -> TextIO:
        run_dir = state_directory(self.root) / "runs" / self.run
        run_dir.mkdir(parents=True, exist_ok=True)
        self._file = (run_dir / f"{self.worker}.jsonl").open("a", encoding="utf-8", newline="\n")
        if not self.managed:
            self.managed = True
            atexit.register(self.finish)
        return self._file

    def _close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


recorder = Recorder.from_environment()


def state_directory(root: Path) -> Path:
    """Create `.xpt/` under `root` if needed, ignored by git, and return it."""
    directory = root / DIRECTORY
    directory.mkdir(parents=True, exist_ok=True)
    gitignore = directory / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n", encoding="utf-8")
    return directory


def load_run(root: Path, run: str | None = None) -> list[Observation]:
    """Read every observation of one run, the latest when `run` is None."""
    directory = root / DIRECTORY
    if run is None:
        run = latest_run(root)
        if not (directory / "runs" / run).is_dir():
            return []
    run_dir = directory / "runs" / run_id(run)
    if not run_dir.is_dir():
        raise RecordError(f"there is no run {run} in {(directory / 'runs').as_posix()}.")

    def parse(data: object) -> Observation:
        return from_record(data, lambda site: _from_position(root, run_dir, site))

    return [o for path in sorted(run_dir.glob("*.jsonl")) for o in read_jsonl(root, path, parse)]


Resolve = Callable[[dict[str, object]], CallSite | Unlocatable]


def _from_position(root: Path, run_dir: Path, site: dict[str, object]) -> CallSite | Unlocatable:
    """The call site at the position another language's library recorded."""
    source = locate_copy(run_dir, json_str(site, "source"))
    column = json_int(site, "column") if "column" in site else None
    found = locate(root, json_str(site, "path"), source, json_int(site, "line"), column)
    if "file" not in site or isinstance(found, Unlocatable):
        return found
    file = relative_path(json_str(site, "file"), root)
    copied = json_str(site, "file_copy")
    data = locate_copy(run_dir, copied).read_bytes() if copied else None
    return replace(found, file=file, arg_sha=sha(data))


def locate_copy(run_dir: Path, name: str) -> Path:
    if not _COPY.fullmatch(name):
        raise ValueError(f"{name!r} does not name a file the run copied.")
    return run_dir / COPIES / name


def _no_position(site: dict[str, object]) -> CallSite | Unlocatable:
    raise ValueError("a position is resolved only when its run is loaded.")


def source_digest(root: Path, run: str) -> str | None:
    """The project source digest stored with a run, None when the run has none."""
    path = root / DIRECTORY / "runs" / run_id(run) / SOURCE
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text if _SHA.fullmatch(text) else None


def _write(path: Path, text: str) -> None:
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def latest_run(root: Path) -> str:
    latest = root / DIRECTORY / "latest"
    if not latest.is_file():
        raise RecordError(f"{latest.as_posix()} does not exist. Run the tests to record a run.")
    return run_id(latest.read_text(encoding="utf-8").strip())


def run_ids(root: Path) -> list[str]:
    """The ids of the run directories under `.xpt/runs`, oldest first."""
    runs = root / DIRECTORY / "runs"
    return sorted(p.name for p in runs.glob("*") if _RUN_ID.fullmatch(p.name) and p.is_dir())


def read_jsonl(root: Path, path: Path, parse: Callable[[object], T]) -> list[T]:
    """Parse each line of a JSON Lines file under `root`, naming the file and line of a bad one."""
    shown = path.relative_to(root).as_posix()
    parsed = []
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, 1):
            try:
                parsed.append(parse(json.loads(line)))
            except ValueError as error:
                raise RecordError(f"{shown}:{number}: {_reason(error)}") from error
    return parsed


def _reason(error: ValueError) -> str:
    if isinstance(error, json.JSONDecodeError):
        return f"not JSON ({error.msg} at column {error.colno})"
    return str(error)


def _encode(o: Observation) -> str:
    return json.dumps(to_record(o), ensure_ascii=False, allow_nan=False)


def to_record(o: Observation) -> dict[str, object]:
    record: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "run": o.run,
        "test": o.test,
        "site": _encode_site(o.site),
        "status": o.status,
        "detail": o.detail,
    }
    if o.expected is not None:
        record["expected"] = to_json(o.expected)
    if o.actual is not None:
        record["actual"] = to_json(o.actual)
    record.update(o.options.fields())
    if o.key is not None:
        record["key"] = to_json(o.key)
    return record


def _encode_site(site: CallSite | Unlocatable) -> dict[str, object]:
    if isinstance(site, Unlocatable):
        return {"kind": "unlocatable", "reason": site.reason, "path": site.path, "line": site.line}
    stored = {"file": site.file} if site.file else {}
    return {
        "kind": "call",
        "path": site.path,
        "qualname": site.qualname,
        "callee": site.callee,
        "ordinal": site.ordinal,
        "arg_sha": site.arg_sha,
        "line": site.line,
        **stored,
    }


def _without_values(o: Observation, size: int) -> Observation:
    value = o.actual if o.actual is not None else o.expected
    text = canonical(value) if value is not None else ""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    detail = f"too large: {size} bytes, sha256 {digest}"
    return Observation(o.run, o.test, o.site, o.status, None, None, detail, o.options, o.key)


def versioned(data: object) -> dict[str, object]:
    """The record as an object, if it carries the schema version this xpt reads."""
    record = json_object(data, "the record")
    version = record.get("schema_version")
    if version != SCHEMA_VERSION:
        raise ValueError(f"schema_version is {version!r}, and this xpt reads version 1.")
    return record


def from_record(data: object, resolve: Resolve = _no_position) -> Observation:
    record = versioned(data)
    status = json_str(record, "status")
    if status not in _STATUSES:
        raise ValueError(f"status must be one of {', '.join(_STATUSES)}, got {status!r}.")
    place = json_object(record.get("site"), "site")
    site = resolve(place) if place.get("kind") == "position" else _decode_site(place)
    test = json_str(record, "test")
    if not test:
        test = f"{site.path}::{site.qualname}" if isinstance(site, CallSite) else site.path
    return Observation(
        run=json_str(record, "run"),
        test=test,
        site=site,
        status=status,
        expected=_value(record, "expected"),
        actual=_value(record, "actual"),
        detail=json_str(record, "detail"),
        options=_options(record),
        key=_value(record, "key"),
    )


def _options(record: dict[str, object]) -> Options:
    try:
        return options(
            record.get("atol", 0.0),
            record.get("rtol", 0.0),
            record.get("ignore", []),
            record.get("unordered", False),
        )
    except TypeError as error:
        raise ValueError(str(error)) from None


def _decode_site(site: dict[str, object]) -> CallSite | Unlocatable:
    kind = site.get("kind")
    if kind == "unlocatable":
        return Unlocatable(json_str(site, "reason"), json_str(site, "path"), json_int(site, "line"))
    if kind == "call":
        return CallSite(
            json_str(site, "path"),
            json_str(site, "qualname"),
            json_str(site, "callee"),
            json_int(site, "ordinal"),
            json_str(site, "arg_sha"),
            json_int(site, "line"),
            json_str(site, "file") if "file" in site else "",
        )
    raise ValueError(f'site.kind must be "call" or "unlocatable", got {kind!r}.')


def json_object(data: object, name: str) -> dict[str, object]:
    if not isinstance(data, dict):
        raise ValueError(f"{name} must be a JSON object, got {data!r}.")
    return cast(dict[str, object], data)


def json_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string, got {value!r}.")
    return value


def line_numbers(data: object, name: str) -> list[int]:
    if not isinstance(data, list) or not all(
        isinstance(n, int) and not isinstance(n, bool) for n in data
    ):
        raise ValueError(f"{name} must be a list of line numbers.")
    return [int(n) for n in data]


def json_int(data: dict[str, object], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{key} must be an integer, got {value!r}.")
    return value


def _value(data: dict[str, object], key: str) -> Value | None:
    if key not in data:
        return None
    try:
        return from_json(data[key])
    except ValueError as error:
        raise ValueError(f"{key}: {error}") from error
