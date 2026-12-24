# TypeScript, Go, and Rust

xpt works in TypeScript, Go, and Rust tests too. Each language has a small library that compares values inside its own test runner. The `xpt` command runs the runners, reports every failed call, and writes accepted values into the test source.

`xpt test` finds every project under the current directory and runs its tests:

| Project | Found by | Command |
|---|---|---|
| pytest | `pytest.ini`, or a `pyproject.toml` that names pytest | `uv run pytest` with a `uv.lock`, otherwise `python -m pytest` |
| Vitest | A `package.json` that depends on Vitest or runs it in a script | `vitest run` |
| Bun | A `package.json` with a `bun test` script | `bun test` |
| Go | `go.mod` | `go test ./...` |
| Rust | `Cargo.toml` | `cargo test --workspace --no-fail-fast` |

```text
$ xpt test
4a1c  svc/cart_test.go:18  mismatch  1 test
  value.Total: 12 -> 15
  1 changed, 3 unchanged
e07b  web/cart.test.ts:9  missing  1 test
  actual: { total: 15, items: ["apple"] }
2 failures in run 20261222T150800-b910 (1 missing, 1 mismatch), 2 acceptable. Next: xpt accept 4a1c e07b
go svc: failed in 0.4s, 1 expect() call
vitest web: failed in 0.9s, 1 expect() call
```

`xpt accept`, `xpt reject`, `xpt show`, and the rest work the same for every language. `xpt test web svc` runs only the projects in those directories. A project that another one already tests, such as a Cargo workspace member, is not run twice. For any other runner or for extra arguments, give the command: `xpt test -- go test -run TestCart ./...`.

Under `xpt test`, a failed call is recorded and its test runs on, so one run reports every failed call. The runner itself then exits 0, and `xpt test` exits 1. When you start the runner yourself, a failed call fails its test as usual and nothing is recorded.

An accepted value is printed at the indentation of the call. Go files that were formatted stay formatted. So do files in every language if the project uses [xfmt](https://harville-labs.github.io/xfmt/): xpt runs it on them when there is an `xfmt.toml` and `xfmt` is on the `PATH`. With another formatter, run it after accepting.

## TypeScript

The npm package `@harville-labs/xpt` is not published yet.

```ts
import { expect } from "@harville-labs/xpt";
import { test } from "vitest";

test("cart", () => {
  expect(total(cart)); // xpt accept writes the second argument
  expect.file(render(cart), "cart.html"); // kept in a file beside the test
});
```

It works in Vitest and `bun test`. If a file also needs the runner's own `expect`, import one of them under another name.

Values compare like `toStrictEqual`: `undefined`, `0` and `-0`, and values of different types all differ. xpt records JSON values, `undefined`, `bigint`, `Date`, `Map`, `Set`, `RegExp`, typed arrays, and the built-in errors by name and message. It refuses functions, symbols, class instances such as `Buffer`, arrays with holes, errors with a `cause` or other fields, and values that contain themselves. Expect a field or a plain copy of those.

## Go

```sh
go get github.com/Harville-Labs/xpt/go
```

```go
import "github.com/Harville-Labs/xpt/go"

func TestCart(t *testing.T) {
	xpt.Expect(t, NewCart("apple")) // xpt accept writes the third argument
	xpt.ExpectFile(t, render(cart), "testdata/cart.html")
}
```

Accept writes composite literals with the fields that are not zero. A type from another package needs that package imported in the test file, and accept says which one is missing. `xpt.Ptr[int](3)` is written for a pointer to a number or a string, and `xpt.As[Level](2)` for a named type inside an interface.

A nil slice or map differs from an empty one. Times compare as instants and are written in UTC. xpt refuses functions, channels, generic types, and another package's unexported types and structs with unexported fields. For an error, expect `err.Error()`.

Go reports only the line of a call, so put one `xpt.Expect` on a line.

## Rust

Install the crate:

```sh
cargo add --dev xpt
```

```rust
use xpt::{expect, expect_file};

#[test]
fn cart() {
    expect!(Cart::new("apple")); // xpt accept writes the second argument
    expect_file!(render(&cart), "cart.html");
}
```

Rust can't list a value's fields at run time, so the expected value is text. A string is compared as it is, and any other value by its `{:#?}` output:

```rust
expect!(Cart::new("apple"), r#"
    Cart {
        items: [
            "apple",
        ],
    }
"#);
```

xpt strips the indentation of the code around a literal that starts on its own line. `HashMap` and `HashSet` print in a different order on every run, so expect a `BTreeMap` or a sorted `Vec`.
