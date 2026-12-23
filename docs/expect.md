# expect()

```python
from xpt import expect

expect(actual)  # missing: fails and records actual
expect(actual, expected)  # passes when actual equals expected, fails with a diff otherwise
expect(actual, expected, atol=1e-6)  # floats pass when within the tolerance
expect(actual, expected, ignore=['value["id"]'])  # leave volatile dict entries out
expect(actual, expected, unordered=True)  # lists compare as multisets
expect(actual, {1: 2, 2: 4}, key=n)  # one expected value per parametrized case
expect.output(capsys)  # captured stdout and stderr as lists of lines
expect.raises(lambda: parse("x"))  # missing: fails and records what parse raised
with expect.raises():  # the same for a block of statements
    parser.feed(data)
```

`expect` compares `actual` with `expected`. When they differ, or when `expected` is left out, the test fails with `ExpectationFailed` and xpt records the actual value under `.xpt/` so `xpt accept` can write it into the source.

Pass `expected` as the second positional argument or as `expected=`. When accepting, xpt replaces the argument where it is.

## Every failure in one run

In a pytest test function, the test runs on after a failing `expect` and fails when it ends. The report lists every failing call, and one `xpt accept` writes them all. If the test then raises, that error is listed after them.

A call that runs many times, as in a loop, is one call site. If its values differ, or it passes for one value and fails for another, xpt reports a conflict and lists each value. Give each case its own `expect`, or pass [`key=`](#parametrized-tests) so one dict holds every case.

These tests still stop at the first failure:

- Hypothesis tests, tests that use the `subtests` fixture, and `unittest.TestCase` methods, which act on the exception themselves.
- Any test run with `--pdb`, so the debugger opens at the failing call.
- Any test run with `--expect-stop`. Use it when a test catches the failure on purpose, such as a retry helper or `pytest.raises(AssertionError)` around an `expect`.

A test also stops after 100 failing calls.

## Values xpt can record

| Type | Notes |
|---|---|
| `str`, `int`, `float`, `bool`, `None` | `True` and `1` are different values. `nan`, `inf`, and `-0.0` round-trip. |
| `complex` | Written as `complex(real=1.0, imag=2.0)`. |
| `bytes` | Written as `b"abc"`. |
| `list`, `tuple`, `dict` | Order is kept. Dict keys can be any supported value. |
| Named tuples, `types.SimpleNamespace` | Written as `Size(w=1, h=2)` and `SimpleNamespace(a=1)`. |
| Compiled patterns | Written as `re.compile("a+")`, with `flags=` when it has any. |
| Classes | Written by name, `int` or `Size`, when the class can be imported by that name. |
| `set`, `frozenset` | Members are sorted when written, so the source does not depend on hash order. |
| Dataclasses | Must compare by value (`eq=True`, the default) and have every field in `__init__`. |
| NumPy arrays and scalars, PyTorch tensors | Written as `np.array([...], dtype="float32")` or `torch.tensor([...], dtype=torch.float32)`. An array over 10,000 elements is written as a digest instead (see [Large arrays](#large-arrays)). Complex dtypes are written with `complex(...)` elements. A tensor on a device other than the CPU adds `device="mps:0"`. A NumPy scalar is recorded as the Python number it holds. |
| pandas `Series` and `DataFrame` | Written as `pd.Series([...], dtype=..., name=..., index=[...])` and `pd.DataFrame({"col": [...]})`. A default index is left out. A named index, or one whose dtype pandas would not infer, is written as `pd.Index([...], dtype=..., name=...)`, and a multi-level one as `pd.MultiIndex.from_tuples([...], names=[...])`. Multi-level columns are tuple keys. A frame column whose dtype `pd.DataFrame` would not infer from its values is refused. |
| Exceptions | Written as `ValueError("bad")`: the exact type and its `args`. One with `__notes__`, or one whose class can't be rebuilt by calling it with its `args`, is written as `expect.exception(ValueError, "bad", notes=["..."])`. See [Exceptions](#exceptions). |
| `datetime`, `date`, `time`, `timedelta`, `timezone` | Written as `datetime(2000, 1, 1, 12, tzinfo=timezone.utc)`, `date(2000, 1, 1)`, `time(9, 30)`, and `timedelta(days=1, seconds=30)`. Trailing zero arguments are left out. A `tzinfo` is `timezone.utc`, a fixed offset such as `timezone(timedelta(seconds=3600))`, or a `ZoneInfo("Europe/London")` by its key; any other `tzinfo` is refused. |
| `uuid.UUID`, `decimal.Decimal` | Written as `UUID("...")` and `Decimal("1.10")`. A decimal keeps its exponent, so `Decimal("1.10")` is not written as `Decimal("1.1")`, although the two compare equal. A decimal NaN equals a NaN of the same kind, like `float("nan")`. |
| `pathlib` paths | `Path`, `PosixPath`, and `WindowsPath` are written as `Path("a/b")` with forward slashes, so the test builds the same path on every system. `PurePosixPath` and `PureWindowsPath` keep their flavour: `PureWindowsPath("C:/a")`. |
| Enum members | Written by name, `Color.RED`, for `Enum`, `IntEnum`, `StrEnum`, and `Flag`. A member with no name of its own, such as a combination of flags, is written as a call, `Perm(3)`. |
| Pydantic models, attrs classes, protobuf messages | Written as a constructor call with keyword arguments: Pydantic by field alias, plus extra fields; attrs by `__init__` alias; protobuf by the fields that are set. A protobuf message that sets extensions is wrapped as `expect.with_extensions(msg, extensions={"pkg.name": value})`. |

Anything else fails with a message that names where the value is and its type:

```text
value["handler"] is a builtins:builtin_function_or_method; xpt cannot record it.
Register its class with xpt.register or expect a field of it instead.
```

For any other type, expect a field or a plain conversion of the value, for example `expect(str(value))` or `expect(dataclasses.asdict(obj))`.

Two instances of a class with no `__eq__` are never equal, so xpt refuses them and suggests `vars(obj)`.

### Large values

Pass `expect.file` to keep a value in its own file, relative to the test file:

```python
def test_report():
    expect(build_rows(), expect.file("data/rows.json"))
    expect(render_page(), expect.file("data/page.html"))
```

A `.json` file holds any value xpt can record. Any other file holds text or bytes exactly as they are. `xpt accept` writes the file and leaves the test alone, and refuses if the file changed since the run. A file outside the project is never written. In a parametrized test, name a file per case: `expect.file(f"{name}.json")`.

`xpt accept` refuses to add more than 200 lines to a test and suggests `expect.file`. `--force` writes them anyway.

### Your own classes

Register a class to record it as a keyword call to its constructor. Pass a function that returns the keyword arguments that rebuild an instance:

```python
import xpt

xpt.register(Money, lambda m: {"cents": m.cents, "currency": m.currency})

expect({"price": Money(250)}, {"price": Money(cents=250, currency="USD")})
```

Register at import time, in the module that defines the class or in `conftest.py`. The class must define `__eq__`, because xpt compares the actual value with the rebuilt expected one. `register` raises `TypeError` otherwise. Each key must be a valid keyword argument. A registration applies to that class only, not its subclasses, and takes precedence over how xpt would otherwise write it, so a dataclass can leave out a cache field.

xpt has no dependency on NumPy, PyTorch, pandas, Pydantic, attrs, or protobuf. It recognizes their types by class name and never imports them, so there is nothing extra to install.

Other subclasses of builtins and of the standard-library types above are refused rather than recorded as their base type, because writing `"a"` where the code returns `Name("a")` would hide a real difference. Enum members are the exception: `Color.RED` is written by name, never as its value. A value that contains itself is refused and the message names the path to the cycle.

## Comparison

A call passes when `actual == expected`. Arrays, tensors, and pandas objects are the exception, because their `==` compares element by element: they pass only when both sides have the same type, shape, and dtype and every element is equal. A tensor must also be on the same device, and a pandas object must have an equal index, with the same names and dtype. `nan` equals `nan`, both as a plain float and as an array element in the same place, so a recorded `float("nan")` passes. Lists, tuples, dicts, and dataclasses that hold arrays are compared item by item the same way. When it fails, the diff and the grouping of repeated calls use the same structural equality, so `1` and `1.0` are equal. A dataclass is compared field by field, and its class must be the same. Dates, times, and durations are diffed by field too, as in `value["created_at"].hour: 8 -> 9`, and a time zone that only one side has reads as added or removed at `.tzinfo`. A UUID, decimal, path, time zone, or enum member is diffed as one value: `value["id"]: UUID("...1") -> UUID("...2")`.

### Tolerances

`atol` and `rtol` let floats differ a little. A float passes when `|actual - expected| <= atol + rtol * |expected|`, both are 0 by default, and both must be finite and 0 or more. The rule applies to every float in the value, to each element of a float array, tensor, or pandas column, and to the real and imaginary parts of a complex number on their own. Integers, integer arrays, strings, and everything else still compare exactly, so `expect(2, 1, atol=5)` fails. An integer next to a float uses the tolerance. An infinity equals only an infinity of the same sign, and `nan` equals `nan`. The failure header names the tolerance, as in `expect() mismatch (atol=0.001):`, and the diff lists only the values outside it. The tolerance is recorded with the run, so `xpt failures`, `xpt show`, and the end-of-session summary show the same diff, and `xpt accept` keeps the keywords in the source.

### Ignoring volatile fields

`ignore` takes a list of paths to dict entries that change from run to run, such as timestamps and generated ids. Each path is written the way a diff prints it, starting at `value`, so you can copy it from a failure:

```python
expect(create_user(), {"name": "ada"}, ignore=['value["id"]', 'value["created"]'])
expect(list_rows(), [{"v": 1}, {"v": 2}], ignore=['value[...]["id"]'])
expect(load(), Config(meta={"host": "a"}), ignore=['value.meta["pid"]'])
```

When the volatile value is a timestamp, a UUID, or a random choice, the [`xpt_deterministic`](pytest.md#deterministic-tests) fixture can pin it instead, so you can expect it rather than ignore it.

`[...]` matches every item of a list or tuple and every value of a dict. A path can pass through a dataclass field with `.name`, and a key can be a string, a number, a bool, or `None`. xpt removes the named entries from both sides before it compares, so the expected value may leave them out, and the value xpt writes when you accept leaves them out too. A path that names nothing in the value is fine; it ignores nothing.

Only dict entries can be ignored. A path that ends at a list item fails and suggests `unordered=True` or a key inside the items. A path that ends at a dataclass or model field fails too, because xpt must write every field to rebuild the object; expect `dataclasses.asdict(value)` or a dict of the fields you care about instead. These errors appear only when the call fails, since a call whose values are already equal returns before the paths are applied. A path xpt can't read, such as one not starting at `value` or one with a tuple key, raises `ValueError` and shows how to write one.

### Unordered lists

`unordered=True` compares every list and tuple in the value as a multiset: order is ignored, and repeated items must match in count. It applies at every depth, but not to the elements of an array, tensor, or pandas object, nor to a digest. Sets and dict keys already ignore order. Within a tolerance, an item matches any item within it. The diff lists unmatched items as `removed` and `added` at the list's path. xpt writes accepted values with every list sorted, so the source stays stable from run to run.

The failure header names every option in force, as in `expect() mismatch (atol=0.001, unordered, ignore=value["id"]):`. `ignore` and `unordered` are recorded with the run like the tolerance, so `xpt failures`, `xpt show`, and the end-of-session summary show the same diff, and `xpt accept` keeps the keywords in the source.

### Parametrized tests

A parametrized test that calls `expect` once runs one call site with many values. Without help, its cases disagree and xpt reports a conflict. Pass `key=` with the case's parameter, and give `expected` as a dict from each key to that case's expected value:

```python
@pytest.mark.parametrize("n", [1, 2, 3])
def test_double(n):
    expect(double(n), {1: 2, 2: 4, 3: 6}, key=n)
```

Each case compares against its own entry. A mismatch names the case in its path, as in `value[2]: 4 -> 5`, and a key with no entry fails with `expect() has no expected value for key=3`. Start with `expect(double(n), key=n)` and run `pytest --expect-create`; xpt fills the whole dict in one edit. Later, `xpt accept` writes the failing cases into the dict and keeps the passing ones. A new case alone counts as missing, so `--expect-create` adds it without touching the other entries. Entries for cases you delete stay in the dict until you remove them.

The key must be a value xpt can record and use as a dict key, such as a string, a number, or a tuple of them. `ignore` paths and `unordered` apply inside each case's value, so write `'value["id"]'`, not `'value[2]["id"]'`. Two calls with the same key and different values conflict, and so does a call site that mixes calls with and without `key=`.

### Large arrays

An array or tensor over 10,000 elements is too long to read inline, so xpt writes a digest of it:

```python
expect(
    image,
    expect.digest(
        kind="numpy",
        shape=(250, 200),
        dtype="float64",
        sha256="a9b30e873fa795aa986ad625c0d5d324557b71280a09c3b048dd2bb889a3ea87",
        min=0.0,
        max=1.0,
        mean=0.5,
    ),
)
```

The digest equals an array of the same kind, shape, dtype, and device whose bytes hash to `sha256`. The hash covers the elements in C order and little-endian byte order, so `-0.0` and `0.0` differ and `atol` and `rtol` do not apply. `min`, `max`, and `mean` are written for numeric arrays so a reviewer can see what changed, and they are never compared. When the data changes, the diff shows the new hash and the new `min`, `max`, and `mean`.

### Array failures

When more than one element of an array or tensor differs, the failure starts with a count and the largest difference, then lists the first changes by index:

```
expect() mismatch:
  value: 15 of 1200 elements differ, the largest by 0.25 at value[3][1]
  value[3][1]: 0.0 -> 0.25
  value[5][0]: 0.0 -> 0.01
  ...
```

The count needs the same shape on both sides. The largest difference is measured on numbers, so a bool or string array gets the count alone.

A record over 1 MB keeps its status but drops both values. Expect a smaller part of the value instead.

## Exceptions

`expect.raises(fn)` calls `fn` with no arguments and records the exception it raises, so you don't have to guess its type or write a regex for its message:

```python
expect.raises(lambda: parse("x"))
# after xpt accept:
expect.raises(lambda: parse("x"), ValueError("invalid literal for int() with base 10: 'x'"))
```

For code that isn't one call, use the block form. The expected exception is its first argument:

```python
with expect.raises():
    parser.feed(data)
    parser.close()
# after xpt accept:
with expect.raises(ValueError("unexpected end of input")):
    parser.feed(data)
    parser.close()
```

The block form compares when the block ends and follows every rule below, including `subclass=` and `ignore=`. Write `expect.raises(...)` directly as the `with` item. A context manager made earlier and entered later still compares, but xpt can't tell where its expected exception goes, so the failure is `unlocatable`. When a `with` statement holds two `expect.raises()` items, the innermost one catches the exception, and the outer one sees none.

Two exceptions are equal when they have the same type, the same `args`, and the same `__notes__`. The traceback, `__cause__`, `__context__`, and other attributes are not compared or recorded. The type must match exactly. Pass `subclass=True` to let a subclass of the expected type match. When a subclass differs in its args, xpt records it under the expected type, so accepting keeps the type you wrote.

A failure names the part that differs, with `.args` as the path to the arguments:

```text
expect.raises() mismatch:
  value.args[0]: "old" -> "new"
  1 changed, 0 unchanged
```

`ignore=` takes paths the same way as for `expect()`, so it removes dict entries inside the arguments, such as `ignore=['value.args[0]["id"]']`. It can't remove an argument itself, because xpt must write every argument to rebuild the exception.

When `fn` returns instead of raising, the call fails with what it returned, `expect.raises(): parse("3") returned 3 instead of raising.`, and the failure has status `returned`. A block that finishes fails the same way, with `expect.raises(): the with block finished without raising.` and no value. It can't be accepted. Fix the code, or `expect()` the return value instead.

`expect.raises` catches every `Exception` and `SystemExit`. `KeyboardInterrupt`, `GeneratorExit`, and other `BaseException` subclasses pass through, unless the expected value is one of them. A failed `expect()` inside `fn` or the block always passes through, so it reports as itself.

xpt writes an exception as a call to its class with its `args`. It first checks that calling the class with those `args` gives back the same `args`. A class whose `__init__` takes other arguments, such as `json.JSONDecodeError`, fails that check, and so does any exception with notes. Those are written through `expect.exception`, which builds the instance without calling `__init__`:

```python
expect.raises(
    lambda: json.loads(""),
    expect.exception(JSONDecodeError, "Expecting value: line 1 column 1 (char 0)"),
)
expect.raises(load, expect.exception(ValueError, "bad", notes=["while reading app.toml"]))
```

An `ExceptionGroup` is written with its children, as `ExceptionGroup("many", [ValueError("a"), TypeError("b")])`, because they are part of its `args`. Every argument must itself be a value xpt can record.

The class is written by name under the same rules as a dataclass (see below), so a project exception needs an import in the test file. When the file has none, the accept is skipped and the reason names the import to add, such as `JSONDecodeError` from `json.decoder`.

`expect(error, ValueError("bad"))` compares a caught exception the same way, and an exception inside a dict or list is recorded the same way.

## Writing a dataclass, model, or array

xpt writes a dataclass by its class name, for example `Order(id=7, items=["apple"], total=12.5)`, but only when the test file can refer to it at module level. It uses the first of these that the file has:

1. `from shop import Order`, which writes `Order(...)`.
2. `import shop` or `import shop as s`, which writes `shop.Order(...)` or `s.Order(...)`.
3. Any other module-level binding of the name `Order`, such as a class statement or an assignment.

Arrays, tensors, and enum members work the same way, so a file with `import numpy as np` gets `np.array(...)` and a file with `import torch` gets `torch.tensor(..., dtype=torch.float32)`. When the file has none of these, the accept is skipped and the reason names the import to add.

The standard-library types above are the exception: when the file has no way to name `datetime`, `timezone`, `UUID`, `Decimal`, `Path`, `PurePosixPath`, `PureWindowsPath`, or `ZoneInfo`, accept adds the import, as in `from datetime import datetime, timezone`, after the file's leading imports. It doesn't add one that would shadow a name the file already uses anywhere, such as a local variable called `UUID`, or when the file has a `from ... import *`; that accept is skipped with the reason. The new line isn't sorted with the others, so run `ruff check --fix` or isort afterwards if the project checks import order.

## Output

`expect.output` expects what a test printed, or what a subprocess wrote and returned:

```python
def test_build(capsys):
    main(["build", "--dry-run"])
    expect.output(capsys, {"stdout": ["would build 2 files"], "stderr": []})


def test_cli():
    result = subprocess.run(["mytool", "--version"], capture_output=True, text=True)
    expect.output(result, {"stdout": ["mytool 1.2"], "stderr": [], "returncode": 0})
```

The first argument is the `capsys` or `capfd` fixture, or a `subprocess.CompletedProcess`. Each stream is a list of lines, so a failure names the line that changed, as in `value["stdout"][3]: "built 2 files" -> "built 3 files"`. A final newline ends the last line rather than adding an empty one. A process also records its `returncode`, and a stream it did not capture, such as `stderr=subprocess.STDOUT`, is left out. Bytes are decoded as UTF-8, and a byte that is not valid UTF-8 is written as an escape such as `\xff`. Start with `expect.output(capsys)` and accept it like any other expectation; the dict goes in as the second argument.

Before comparing, xpt normalizes each line:

1. The project root, pytest's `rootdir` or the current directory without pytest, becomes `<root>`.
2. The temporary directory becomes `<tmp>`. A directory made by `tempfile.mkdtemp()` or pytest's `tmp_path` becomes `<tmp>` as a whole, so the random or numbered part does not change between runs.
3. Trailing whitespace is dropped, including the `\r` of a Windows line ending.

Both sides of the comparison see the normalized text, and xpt records it. When a rule changed the output of a failing call, the failure says so in a line such as `output normalized: the project root -> <root>, trailing whitespace dropped.` Pass `normalize=False` to compare the lines exactly as printed. The rules are fixed. For anything else that changes between runs, such as a timestamp, leave a whole stream out with `ignore=['value["stderr"]']`, or clean the text yourself and expect its lines with `expect(text.splitlines())`. `key=` works as it does for `expect`.

Reading `capsys` or `capfd` consumes what they captured, as `readouterr()` does, so that output is not in pytest's captured-output section when the test fails. The failure diff and the recorded actual value hold all of it.

## Helpers

A helper that calls `expect` for its caller passes `_depth=1`. The failure then points at the caller's line, and accept writes the expected value into the caller's call:

```python
def check(actual, expected=None, *, label=""):
    expect(actual * 2, expected, _depth=1)


def test_it():
    check(21, label="half")
```

`xpt accept` turns the test's line into `check(21, 42, label="half")` and leaves the helper alone.

## Calls xpt can't rewrite

xpt finds a call by its function, its position among the `expect` calls in that function, and a hash of the expected argument's text. A failure is reported as `unlocatable`, and never accepted, when:

- the code has no source file, as with `exec`
- the file no longer parses
- the file changed after it was imported
- one line holds several calls and Python ran with `-X no_debug_ranges`

The comparison still runs in each case, so the test still fails or passes correctly.

## Without pytest

`expect` works in plain `unittest` and in scripts. Without the pytest plugin, xpt records under the current directory and writes the run when the process exits. `XPT_NO_RECORD=1` turns recording off. `with xpt.deterministic.deterministic(test_id):` pins the clock, `random`, and `uuid` as the [`xpt_deterministic`](pytest.md#deterministic-tests) fixture does.
