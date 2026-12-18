# AGENTS.md

xpt is an inline expect-testing library for Python.

```bash
uv sync --locked && uv run ruff format --check && uv run ruff check && uv run ty check && uv run pytest
```

```
src/xpt/          the package
tests/            pytest tests
docs/             the published site: user guides and reference
docs/prototypes/  throwaway prototypes, excluded from lint and type checks
bench/            the agent benchmark harness
```
