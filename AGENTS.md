# AGENTS.md

xpt is an inline expect-testing library for Python, TypeScript, Go, and Rust.

```bash
xfmt --check .
uv sync --locked && uv run ty check && uv run pytest
(cd js && bun install --frozen-lockfile && bun run check && bun run build)
(cd go && go vet ./... && go test ./...)
(cd rust && cargo clippy --all-targets -- -D warnings && cargo test)
```

`xfmt .` formats every language, and `xfmt.toml` pins its version: `cargo install xfmt --locked --version 0.2.0`.

```
src/xpt/          the package, and the xpt command for every language
src/xpt/languages/  finds and rewrites calls in TypeScript, Go, and Rust source
js/ go/ rust/     each language's library, which only compares and records
tests/            pytest tests
docs/             the published site: user guides and reference
docs/prototypes/  throwaway prototypes, excluded from xfmt and type checks
bench/            the agent benchmark harness
```
