# Finding weak tests

Coverage shows that a test ran a line. It doesn't show that the test would fail if the line were wrong. `xpt mutate` checks that. It breaks each changed line on purpose, runs the tests that reach it, and lists the breaks no test noticed.

```text
$ xpt mutate
src/shop/price.py:4 total: no test noticed this break
  - if quantity >= 10:
  + if quantity > 10:
  ran: tests/test_price.py::test_total
  next: strengthen a test. Add a case where `quantity` equals `10`, with expect(...).
src/shop/price.py: no test runs line 14. Write one first.
Tests caught 6 of 7 breaks and missed 1, in 2s (since main).
```

A break that no test noticed means a bug in that place would pass too. Write a test for it, or strengthen one that ran, and run the command again. The break is then caught and no longer listed.

## Choosing what to break

```text
xpt mutate [--since REF | --all] [--budget SECONDS] [PATH[:LINE[-LINE]] ...] [-- COMMAND [ARG ...]]
```

- By default it breaks the lines changed against the default branch, staged, unstaged, and untracked, as [`xpt coverage`](cli.md#xpt-coverage) does. `--since REF` names another base.
- A path narrows that to the changed lines in a file or directory. A path with line numbers, such as `src/shop/price.py:4` or `src/shop/price.py:4-9`, breaks those lines whether or not they changed. `--all` breaks every line.
- Tests, `conftest.py`, build files, and files in `tests`, `testdata`, `examples`, and similar directories are never broken.
- A command after `--` says which tests to run, such as `-- pytest tests/test_price.py -n 3`. It is the fastest way to work in a large project, because xpt runs the tests once before it breaks anything.

## The time it takes

xpt first runs the tests with no break, to record which lines each test runs and how long it takes. Then it tries breaks for up to 30 seconds. `--budget SECONDS` changes that. The first run and the break in progress when the time is up are not cut short. When breaks are left, a line says how many. The first break of every line is tried before the second of any, so a short budget still covers as many lines as it can.

When `.xpt/map.json` from [`pytest --xpt-map`](cli.md#xpt-affected-command-arg) is current, and no command is given, xpt uses it and skips the first run.

A break can make a loop run without end or fill the memory. Each run is stopped, with every process it started, after 5 seconds plus four times what the same tests normally take, or when it uses more than 2 GB and more than four times the usual memory. A stopped break counts as caught.

## Your files are not touched

The breaks are made in a temporary copy of the repository, with your uncommitted changes in it. Nothing in your working tree is written, not even when the command crashes or is killed. Ctrl-C and SIGTERM stop the tests, delete the copy, and print what was found so far. Only `kill -9` leaves the copy, `xpt-mutate-*` in the temporary directory, and a test run that may still be going.

The copy also gets ignored files, such as `.env` or built modules, up to 200 MB in all. Virtual environments and installed packages are linked, not copied. Caches and Cargo's `target` are left out, so a Rust project is built once from the start.

!!! warning "The tests run many times, with bugs in the code"
    Your code runs for real with each break in it. Tests that reach outside the project, such as a shared database, a paid API, or a fixed path in your home directory, do so once per break, and a broken line may do the wrong thing there. Leave such tests out with a command after `--`.

## What it breaks

| Break | Example |
|---|---|
| A boundary | `a < b` becomes `a <= b` |
| A comparison | `a == b` becomes `a != b`, `x is None` becomes `x is not None` |
| Logic | `a and b` becomes `a or b` |
| A condition | `if not a` becomes `if a`, `if ready()` becomes `if not ready()` |
| A returned value | `return total` becomes `return None` |
| A call whose result is unused | `rows.append(row)` is removed |
| An error | `raise ValueError(...)` is removed |
| A constant | `True` becomes `False`, `rows[1:]` becomes `rows[2:]` |
| Arithmetic | `a + b` becomes `a - b` |

It leaves alone code whose break would say nothing about the tests: log calls, closing and sleeping, annotations, docstrings, `assert`, `__repr__`, `if TYPE_CHECKING:`, checks of the platform or Python version, decorators, and constants named in capitals. `# pragma: no mutate` and `# pragma: no cover` on a line skip it.

Some breaks change nothing a test could see, such as a condition that another line repeats. When you have read a listed break and found it harmless, leave it.

## Languages

| Language | Which tests run for a break | Limits |
|---|---|---|
| Python | The tests that ran the line, the fastest first, up to the first failure | pytest with the xpt plugin. Lines that only a subprocess of a test runs count as not run by any test. |
| TypeScript, JavaScript | The test files that import the file, in the closest Vitest or `bun test` project | Code inside JSX is not broken. Types are not checked. |
| Go | The packages whose tests build on the package, in the closest module | Of the returned values, only errors, `true`, and `false` are broken. |
| Rust | The packages that depend on the package, in the closest workspace | As for Go, with `return Err(...)`. Code in `#[cfg(test)]` is not broken. |

Outside Python, xpt chooses tests as [`xpt affected`](languages.md#tests-a-change-can-reach) does, so it can't tell which of them run a line. With a command of your own, it runs that for every break. A listed break there may be on a line no test runs at all, and tests of another project or language that reach the code are not run. The breaks are found in the source text without types, so in Go and Rust some don't compile. Those are dropped, and the last line counts them.

## When it stops

If the tests fail before anything is broken, or pass and then fail with no change, xpt says which and exits `2`. A result from such tests would mean nothing. At the end it runs the tests that caught a break once more without one. A test that fails then is named, because what it caught is in doubt.
