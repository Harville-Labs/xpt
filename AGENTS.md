# AGENTS.md

xpt is an inline expect-testing library for Python. Plans are GitHub issues on `Harville-Labs/xpt`. `docs/design.md` explains the core decisions.

## Check

```bash
uv sync --locked && uv run ruff format --check && uv run ruff check && uv run ty check && uv run pytest
```

The adapter tests in `tests/adapters/` skip unless NumPy, PyTorch, pandas, Pydantic, attrs, and protobuf are installed:

```bash
uv run --locked --group adapters pytest tests/adapters
```

## Layout

```
src/xpt/          the package
tests/            pytest tests
docs/             the published site (zensical.toml): user guides and reference
docs/prototypes/  throwaway prototypes, excluded from lint and type checks
bench/            the agent benchmark harness
```

## Rules

| Invariant | Enforced by |
|---|---|
| No runtime dependencies. `src/xpt` imports only the standard library, and pytest only in `pytest_plugin.py` and `terminal.py`. Adapters recognize library types by class name. | `tests/test_package.py` |
| Recorded values are data: no `eval`, `exec`, `pickle`, `marshal`, or `shelve` | ruff `S102`, `S301`, `S302`, `S307`, `TID251` in `pyproject.toml` |
| A test run never edits source; only accept writes, after the run | `tests/test_expect_create.py`, `tests/test_xdist.py` |
| Accept refuses a change whose expected argument changed since the run | `tests/test_accept.py`, `tests/test_cli_accept.py` |
| Python 3.11 is the floor (`co_positions`, `co_qualname`) | `requires-python`, CI matrix |

## Judgment

A false refusal beats a false accept, but keep accept's guards narrow: a guard that fires on ordinary changes teaches agents to pass `--force`.
