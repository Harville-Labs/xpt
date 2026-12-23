# AGENTS.md

xpt is an inline expect-testing library for Python, TypeScript, Go, and Rust.

```bash
uv sync --locked && uv run ruff format --check && uv run ruff check && uv run ty check && uv run pytest
(cd js && bun install --frozen-lockfile && bun run check && bun run build)
(cd go && test -z "$(gofmt -l .)" && go vet ./... && go test ./...)
(cd rust && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test)
```

```
src/xpt/          the package, and the xpt command for every language
src/xpt/languages/  finds and rewrites calls in TypeScript, Go, and Rust source
js/ go/ rust/     each language's library, which only compares and records
tests/            pytest tests
docs/             the published site: user guides and reference
docs/prototypes/  throwaway prototypes, excluded from lint and type checks
bench/            the agent benchmark harness
```
