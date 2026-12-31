# AGENTS.md

xpt is an inline expect-testing library for Python, TypeScript, Go, and Rust.

```bash
xfmt --check .
uv sync --locked && uv run pytest
(cd js && bun install --frozen-lockfile && bun run test && bun run build)
(cd go && go test ./...)
(cd rust && cargo test)
```

`xfmt .` formats and lints every language, and runs `ty`, `tsc`, `go vet` and Clippy. `xfmt.toml` lists its checks and pins its version. Install that version with `uv tool install xfmt-py==<version>`.

```
src/xpt/          the package, and the xpt command for every language
src/xpt/languages/  finds and rewrites calls in TypeScript, Go, and Rust source
src/xpt/mutation/   breaks changed lines in a copy, for xpt mutate
js/ go/ rust/     each language's library, which only compares and records
tests/            pytest tests
docs/             the published site: user guides and reference
docs/prototypes/  throwaway prototypes, excluded from xfmt and type checks
bench/            the agent benchmark harness
```
