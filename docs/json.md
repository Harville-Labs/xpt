# JSON output

Every `xpt` command takes `--json` and prints one JSON object on stdout. `pytest --xpt-json=PATH` writes the whole pytest report the same way. Each object has `"schema_version": 1`.

## Values

Values use xpt's recorded form. It is plain JSON where JSON can say the type, and a one-key object where it can't:

| Python | JSON |
|---|---|
| `{"a": [1, 2.5, True, None]}` | `{"dict": {"a": [1, 2.5, true, null]}}` |
| `(1,)` | `{"tuple": [1]}` |
| `{1: "x"}` | `{"dict": [[1, "x"]]}` |
| `float("nan")` | `{"float": "nan"}` |
| `b"abc"` | `{"bytes": "YWJj"}`, in base64 |
| `Size(1, 2)`, a named tuple from module `shop` | `{"shop:Size": {"w": 1, "h": 2}}` |
| `re.compile("a+", re.I)` | `{"re:compile": {"": "a+", "flags": 2}}` |
| `int` | `{"ref": "builtins:int"}` |
| `Point(1, "a")` from module `values` | `{"values:Point": {"x": 1, "y": "a"}}` |
| `ValueError("bad", 3)` | `{"builtins:ValueError": {"*": {"tuple": ["bad", 3]}}}` |
| `datetime(2000, 1, 2, 3, tzinfo=timezone.utc)` | `{"datetime:datetime": {"year": 2000, "month": 1, "day": 2, "hour": 3, "minute": 0, "second": 0, "microsecond": 0, "tzinfo": {"ref": "datetime:timezone.utc"}}}` |
| `date(2000, 1, 2)` | `{"datetime:date": {"year": 2000, "month": 1, "day": 2}}` |
| `time(9, 30)` | `{"datetime:time": {"hour": 9, "minute": 30, "second": 0, "microsecond": 0}}` |
| `timedelta(seconds=90)` | `{"datetime:timedelta": {"days": 0, "seconds": 90, "microseconds": 0}}` |
| `timezone(timedelta(seconds=3600), name="CET")` | `{"datetime:timezone": {"": {"datetime:timedelta": {...}}, "name": "CET"}}` |
| `ZoneInfo("Europe/London")` | `{"zoneinfo:ZoneInfo": {"": "Europe/London"}}` |
| `UUID("00000000-0000-4000-8000-000000000001")` | `{"uuid:UUID": {"": "00000000-0000-4000-8000-000000000001"}}` |
| `Decimal("1.10")` | `{"decimal:Decimal": {"": "1.10"}}` |
| `Path("a/b")`, `PurePosixPath("/a")`, `PureWindowsPath("C:/a")` | `{"pathlib:Path": {"": "a/b"}}`, `{"pathlib:PurePosixPath": {"": "/a"}}`, `{"pathlib:PureWindowsPath": {"": "C:/a"}}` |
| `Color.RED` from module `shop` | `{"ref": "shop:Color.RED"}` |
| `Perm.R \| Perm.W` from module `shop` | `{"shop:Perm": {"": 3}}` |

TypeScript and Go values use the same form with their own type names, such as `{"js:Date": {"": "2000-01-02T00:00:00.000Z"}}` and `{"go:[]int": {"": [1, 2]}}`. A Rust value is its text.

A constructor call's field `""` is its one positional argument and adds no step to a path. A date or time records every field, so a diff reads `value.hour: 0 -> 12`. `tzinfo` is left out when it is `None` and `fold` when it is 0. The integer fields must be in range and a `timedelta` normalized, as Python stores it. A UUID is its lowercase hyphenated text, a decimal is `str(Decimal)`, which keeps the exponent, and a path is its text with forward slashes. Reading a record refuses any of these that is malformed or not in that canonical form, rather than writing a different value than was recorded.

A file written by `expect.file("x.json")` uses the same form, except that a dict of string keys is a plain object unless it has exactly one key.

`expected` is left out when there is none, so a recorded `None` stays distinct from a missing expectation.

## Group

`xpt failures --json` returns the run and its groups. Each group is one call site:

```json
{
  "schema_version": 1,
  "command": "failures",
  "run": "20261119T150800-b910",
  "groups": [
    {
      "id": "0eae",
      "site": {"path": "tests/test_demo.py", "line": 5, "qualname": "test_count"},
      "status": "mismatch",
      "acceptable": true,
      "rejected": false,
      "tests": ["tests/test_demo.py::test_count"],
      "detail": "",
      "actuals": [{"dict": {"status": "ok", "count": 4}}],
      "flaky": [],
      "expected": {"dict": {"status": "ok", "count": 3}},
      "changes": [
        {"path": "value[\"count\"]", "op": "replace", "expected": 3, "actual": 4}
      ],
      "unchanged": 1
    }
  ]
}
```

- `status` is one of `missing`, `mismatch`, `conflict`, `unsupported`, `returned`, or `unlocatable`.
- `site.file` is the file that holds the expected value, when the call uses `expect.file`.
- `acceptable` is true for `missing` and `mismatch`.
- `detail` says why a group can't be accepted.
- `actuals` holds the distinct actual values, one when every call agreed.
- `changes` and `unchanged` appear on a mismatch. `op` is `replace`, `add`, or `remove`.
- `flaky` lists the paths whose value changed between stored runs with the same source, empty when none did. See [Flaky](#flaky).

`xpt show ID --json` returns one group in the same form, plus `changed_code`.

## Changed code

`xpt show --json` adds `changed_code` to the group, and `xpt accept --json` adds it to each outcome. See [Changed code](cli.md#changed-code).

```json
"changed_code": {
  "status": "ran",
  "since": "main",
  "functions": [
    {
      "path": "src/shop/price.py",
      "function": "apply_discount",
      "hunks": [
        {"line": 31, "count": 1, "removed": ["    rate = 0.1"], "added": ["    rate = 0.2"]}
      ]
    }
  ],
  "stale": [],
  "note": ""
}
```

- `status` is `ran` when the tests ran changed code, `none_ran` when they ran none, `no_trace` when the run was not traced with `pytest --xpt-trace`, and `no_git` when git could not diff.
- `since` is the ref diffed against, null for `no_trace` and `no_git`.
- `function` is the qualified name of the innermost function or class around the hunk, null at module level.
- A hunk's `line` and `count` are its new lines in the working tree. A removal has `count` 0 and `line` the line before it. `removed` and `added` are the lines as they are in the files, uncut.
- `stale` lists the files the tests ran that changed after the run, left out of `functions`.
- `note` is the git error for `no_git`, empty otherwise.

## Accept and reject

```json
{
  "schema_version": 1,
  "command": "accept",
  "run": "20261119T150800-b910",
  "dry_run": true,
  "outcomes": [
    {"id": "0eae", "site": {"path": "tests/test_demo.py", "line": 5, "qualname": "test_count"},
     "status": "accepted", "reason": ""}
  ],
  "changed": ["tests/test_demo.py"]
}
```

Each accept outcome also has [`changed_code`](#changed-code). An accept outcome's `status` is `accepted`, `already_accepted`, `stale`, `skipped`, `suspect`, or `large`, and `reason` says why it wasn't written. A `suspect` reason names the path and the rule, as in `value["items"] is empty where the expected value had items (rule: empty).` or `value["created_at"] changed between 2 runs with no source change (rule: flaky).`

With `--verify`, the accept object also has `verify`:

```json
"verify": {
  "tests": ["tests/test_demo.py::test_count"],
  "exit_code": 0,
  "passed": true,
  "output": "1 passed in 0.03s.\n"
}
```

`tests` are the pytest node ids that were rerun. `exit_code` is pytest's. When nothing was written, `tests` is empty and `exit_code` and `passed` are null, because pytest did not run. `output` is pytest's combined stdout and stderr. `xpt reject --json` has the same `outcomes`, with `rejected`, `already_rejected`, or `skipped`, and no `changed`.

## Init

```json
{
  "schema_version": 1,
  "command": "init",
  "dry_run": false,
  "path": "AGENTS.md",
  "status": "created",
  "note": "",
  "checks": [
    {"name": "pytest", "ok": true, "detail": "pytest 9.0.1 in /project/.venv/bin/python"},
    {"name": "plugin", "ok": true, "detail": "pytest loads xpt's plugin. Configuration: pyproject.toml."}
  ],
  "mcp": {"path": ".mcp.json", "status": "added", "note": ""}
}
```

`status` is `created`, `added`, `present`, or `kept`. `note` says why a `kept` block was left alone, and is empty otherwise. `mcp` reports `.mcp.json` the same way with `--mcp`, and is null without it.

## Convert

```json
{
  "schema_version": 1,
  "command": "convert",
  "dry_run": false,
  "converted": [{"path": "tests/test_demo.py", "line": 4}],
  "skipped": [{"path": "tests/test_demo.py", "line": 9, "reason": "neither side is a literal."}],
  "changed": ["tests/test_demo.py"]
}
```

A skip's `line` is `null` when the whole file was skipped.

## Flaky

`xpt flaky --json` returns the stored runs and each call site with volatile paths. A group's `flaky` list has the same entries.

```json
{
  "schema_version": 1,
  "command": "flaky",
  "runs": ["20261119T150800-b910", "20261119T151200-c3d1"],
  "sites": [
    {
      "id": "7f3a",
      "site": {"path": "tests/test_order.py", "line": 7, "qualname": "test_create"},
      "run": "20261119T151200-c3d1",
      "flaky": [
        {"path": "value[\"created_at\"]", "kind": "timestamp", "values": 2,
         "runs": ["20261119T150800-b910", "20261119T151200-c3d1"], "spread": null,
         "suggestion": "ignore=['value[\"created_at\"]']"},
        {"path": "value[\"tags\"]", "kind": "order", "values": 2,
         "runs": ["20261119T150800-b910", "20261119T151200-c3d1"], "spread": null,
         "suggestion": "unordered=True"}
      ]
    }
  ]
}
```

- `run` is the newest run that recorded the call site, and the one its paths are judged in.
- `kind` is `timestamp`, `uuid`, `value`, `order`, or `float`. `values` counts the distinct values at the path. `runs` are the runs compared, which share the expected argument and the project source.
- `spread` is the largest difference between the values for a `float`, and null otherwise.
- `suggestion` is the `expect()` keyword that would keep the path stable, or null when none can, as for a path that is not a dict entry.

## Env

`xpt env --json` returns the interpreter and every problem, each section a list that is empty when nothing is wrong.

```json
{
  "schema_version": 1,
  "command": "env",
  "interpreter": {
    "version": "3.12.7",
    "executable": ".venv/bin/python",
    "venv": ".venv",
    "lockfiles": ["uv.lock"],
    "matches_lock": false,
    "problems": []
  },
  "shadowing": [
    {"path": "json.py", "module": "json", "stdlib": true, "distributions": []}
  ],
  "drift": [
    {"name": "requests", "lockfile": "uv.lock", "locked": ["2.32.3"], "installed": "2.31.0"},
    {"name": "idna", "lockfile": "uv.lock", "locked": ["3.7"], "installed": null}
  ],
  "unreadable": []
}
```

- `venv` is null outside a virtual environment. `matches_lock` is null when there is no lockfile.
- `interpreter.problems` holds the `interpreter:` lines' text, and `unreadable` the `lockfile:` lines'.
- `distributions` names the installed distributions a shadowing module hides, and is empty for a standard library module.
- `locked` has more than one version when the lock pins a package differently per platform. `installed` is null for a missing package.

`xpt env NAME --json` returns the interpreter without the lock fields and the module:

```json
{
  "schema_version": 1,
  "command": "env",
  "interpreter": {"version": "3.12.7", "executable": ".venv/bin/python", "venv": ".venv", "problems": []},
  "module": {
    "name": "requests",
    "kind": "file",
    "origin": ".venv/lib/python3.12/site-packages/requests/__init__.py",
    "locations": [],
    "stdlib": false,
    "distribution": "requests",
    "version": "2.32.3",
    "shadows": null
  }
}
```

`kind` is `file`, `namespace` (with `locations` and no `origin`), `built-in`, `frozen`, or `missing`. `shadows` names what a project file hides, as in `the standard library module json`, and is null otherwise.

## Api

`xpt api --json` returns the same names as the text, under the same `--grep` and `--limit`, with each signature in full and its parameters one by one.

```json
{
  "schema_version": 1,
  "command": "api",
  "target": "json.dumps",
  "package": "json",
  "version": null,
  "stdlib": true,
  "python": "3.11.18",
  "modules": [
    {
      "name": "json",
      "doc": "",
      "entries": [
        {
          "name": "dumps",
          "kind": "function",
          "module": "json",
          "resolved": "static",
          "signatures": [
            {
              "text": "(obj, *, skipkeys=False, ..., sort_keys=False, **kw)",
              "params": [
                {"name": "obj", "kind": "positional", "annotation": null, "default": null},
                {"name": "skipkeys", "kind": "keyword_only", "annotation": null, "default": "False"}
              ],
              "returns": null
            }
          ],
          "doc": "Serialize `obj` to a JSON formatted `str`."
        }
      ]
    }
  ],
  "more": 0,
  "unresolved": 0,
  "notes": []
}
```

- `version` is the installed distribution's version, and null for the standard library or a module no distribution names.
- `modules` holds the target module and, with `--depth`, its submodules. `doc` is a submodule's first docstring sentence.
- `kind` is `function`, `class`, `method`, `property`, `variable`, `module`, or `unresolved`. `module` is where the name is defined, which differs from the section for a re-export.
- `resolved` is `static` when read from source or stubs, `import` when read with `--import`, and `none` for an unresolved name, whose `reason` says why.
- `signatures` holds one item per overload, and is null when the constructor can't be read statically. A parameter's `kind` is `positional_only`, `positional`, `var_positional`, `keyword_only`, or `var_keyword`. Annotations and defaults are source text. `async` is true for a coroutine function.
- `value` is a variable's annotation and value as text, a property's type, or a module entry's dotted name. `members` lists a class's methods, properties, and enum members.
- `more` counts the names `--limit` left out. `notes` holds the text lines that follow the names.

## Coverage

`xpt coverage --json` returns every function with changed lines that hold code, including the ones that ran in full. See [`xpt coverage`](cli.md#xpt-coverage).

```json
{
  "schema_version": 1,
  "command": "coverage",
  "since": "main",
  "source": "xpt",
  "tests": 0,
  "changed": 9,
  "not_run": 2,
  "functions": [
    {
      "path": "src/app/load.py",
      "function": "read_rows",
      "changed": [28, 29, 30, 31, 32, 33, 34, 35, 36],
      "not_run": [
        {"line": 31, "text": "        if row.get(\"count\") is None:"},
        {"line": 32, "text": "            raise ValueError(\"missing count\")"}
      ]
    }
  ],
  "stale": [],
  "unmeasured": [],
  "suites": []
}
```

- `source` is `xpt` when xpt ran the command and traced it, `coverage.py` with `--from-coverage`.
- `tests` is pytest's exit code, or without a command the exit code of a project whose tests failed, null when nothing ran, with `--from-coverage` or when no changed line holds code.
- `changed` and `not_run` count lines over every function. A function's `changed` lists its changed lines that hold code. `not_run` gives each one that did not run with its source line, uncut.
- `function` is the qualified name of the innermost function or class, null at module level.
- `stale` lists changed files edited after coverage.py's data file was written, and `unmeasured` changed files that data does not cover. Both are left out of `functions`. Without a command, `unmeasured` holds the changed files that no project's tool covered.
- `suites` holds, without a command, one entry per project that ran: `runner`, `directory`, `command`, its exit `code`, and `problem`, which is null or says why the project was not measured. `code` is then null.

## Mutate

`xpt mutate --json` returns the counts and every break that needs a test. See [Finding weak tests](mutate.md).

```json
{
  "schema_version": 1,
  "command": "mutate",
  "since": "main",
  "budget": 30.0,
  "seconds": 2.104,
  "interrupted": false,
  "made": 8,
  "caught": 6,
  "stopped": 0,
  "survived": 1,
  "invalid": 0,
  "left_out": 0,
  "survivors": [
    {
      "path": "src/shop/price.py",
      "line": 4,
      "function": "total",
      "kind": "comparison",
      "before": "if quantity >= 10:",
      "after": "if quantity > 10:",
      "tests": ["tests/test_price.py::test_total"],
      "next": "strengthen a test. Add a case where `quantity` equals `10`, with expect(...)."
    }
  ],
  "unreached": [
    {
      "path": "src/shop/price.py",
      "line": 14,
      "function": "unused",
      "kind": "return",
      "before": "return 0",
      "after": "return 1"
    }
  ],
  "untested": [],
  "unstable": []
}
```

- `made` is the number of breaks. Each one is `caught`, `stopped` because the tests ran without end, `survived`, `invalid` because it didn't compile, in `unreached`, or counted in `left_out` because the time was up.
- `kind` is `comparison`, `logic`, `condition`, `return`, `call`, `raise`, `constant`, or `math`. `after` is `(removed)` for a statement that was taken out of TypeScript, Go, or Rust, and `pass` in Python. Code over several lines shows its first line and `...`.
- `tests` lists every test that ran, uncut. Outside Python it lists the chosen test files, packages, or targets, or names the suite when all of it ran, as in `all go tests in svc`. `function` is always null there.
- `unreached` lists breaks on lines no test runs, `untested` the files with no test runner, and `unstable` the tests that caught a break and then failed without one.
- `since` is null with `--all`, or when every path has line numbers.

## Affected

`xpt affected --json` prints the selection. See [`xpt affected`](cli.md#xpt-affected-command-arg).

```json
{
  "schema_version": 1,
  "command": "affected",
  "since": "1a2b3c4d5e6f, the map's commit",
  "all": false,
  "reason": null,
  "tests": [
    {"id": "tests/test_price.py::test_total", "reason": "ran src/shop/price.py:apply_discount, which changed"},
    {"id": "tests/test_tax.py", "reason": "new test file"}
  ]
}
```

- `all` is true when every test has to run, and `reason` says why, as `no map of the tests; build it with pytest --xpt-map`. `tests` is then empty.
- `since` is the ref diffed against, null when there was no diff.
- With other projects than one pytest project at the root, `all` is true when at least one project has to run in full, each test also has its project's `directory`, and `suites` gives every project on its own:

```json
{
  "runner": "go",
  "directory": "svc",
  "level": "package",
  "since": "main",
  "all": false,
  "reason": null,
  "tests": [{"id": "./price", "reason": "reaches svc/price/price.go, which changed"}],
  "commands": [["go", "test", "-count=1", "./price"]]
}
```

- `level` is `test`, `file`, `target`, or `package`. `commands` runs the selection from `directory`, and is empty when there is nothing to run.
- `xpt test --affected --json` returns the object of `xpt test` with this one under `affected`. `run` is null when nothing had to run.
- For pytest, each `id` is a pytest node id or a whole test file, and can be passed to pytest as it is. `tests` is empty when no test ran the changed code.

## Test

`xpt test --json` returns the run, its groups in the form above, and one entry per runner. `output` is empty when the runner passed, and `code` is null when it could not start.

```json
{
  "schema_version": 1,
  "command": "test",
  "run": "20261222T150800-b910",
  "suites": [
    {
      "runner": "go",
      "directory": "svc",
      "command": ["go", "test", "./..."],
      "code": 0,
      "seconds": 0.412,
      "output": ""
    }
  ],
  "groups": []
}
```

## Runs

```json
{
  "schema_version": 1,
  "command": "runs",
  "runs": [
    {"id": "20261119T150800-b910", "latest": true, "failures": 1}
  ]
}
```

## pytest `--xpt-json`

```json
{
  "schema_version": 1,
  "exit_code": 1,
  "summary": "1 failed in 0.04s. Next: xpt accept 0eae",
  "counts": ["1 failed"],
  "duration": 0.04,
  "run": "20261119T150800-b910",
  "created": null,
  "accepted": null,
  "failures": [
    {
      "test": "tests/test_demo.py::test_count",
      "when": "call",
      "path": "tests/test_demo.py",
      "line": 5,
      "function": null,
      "callers": [],
      "source": "expect({\"status\": \"ok\", \"count\": 4}, {\"status\": \"ok\", \"count\": 3})",
      "cause": null,
      "detail": {"kind": "expect", "observation": {"...": "..."}},
      "output": {},
      "traceback": "...",
      "group": {"id": "0eae", "...": "..."}
    }
  ]
}
```

- Nothing is truncated. The JSON has every change and the full traceback.
- `created` is null without `--expect-create`. With it, `created` holds `outcomes` and `changed` in the same form as `xpt accept --json`.
- `accepted` is null without `--expect-accept`. With it, `accepted` holds `outcomes` and `changed` in the same form, plus `unknown`, the named ids that matched no failure in the run.
- An expect failure adds `group` in the same form as `xpt failures --json`.
- A compared `assert` adds `changes` and `unchanged`, with sides named `left` and `right`.
