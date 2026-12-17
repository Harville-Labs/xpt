# xpt design

xpt is an inline expect-testing library for Python. A test calls `expect(actual)` or `expect(actual, expected)`. When the value is missing or different, the run records what it saw. A separate command shows the difference and writes an accepted value into the test source, without running the tests again.

It is built for coding agents and must stay just as usable by people. It needs no model, network service, or agent framework.

The guiding question for every decision: does this make writing, running, understanding, or maintaining tests cheaper for a coding agent, without costing correctness or usability for a human?

## Prior art and where we differ

We read the source of all four projects (default branch, November 2026). File references are in `docs/research.md`.

| Capability | expecttest | inline-snapshot | syrupy | ApprovalTests | xpt |
|---|---|---|---|---|---|
| Inline expectations in test source | Strings only | Yes, any value | No | Docstrings only | Yes, any supported value |
| Native values, not strings | No | Yes | Yes (external) | JSON or text | Yes |
| Create missing values | Accept mode | `create` | `--snapshot-update` | Approve file | `accept --missing` |
| Accept later without a rerun | No | No | No | Yes, by moving files | Yes, per change |
| Review per change | No | No, one prompt per category | No | Per file, in a diff tool | Yes |
| Persisted proposed changes | No | No | No | `.received` files | `.xpt/runs/` |
| Stale-source detection | No | No | No | No | Yes |
| Structured path diff | No | No | No | No | Yes |
| JSON output | No | No | No | No | Yes |
| pytest-xdist | Edits from each worker | Disabled under xdist | Locks files | Not handled | Workers record, no edits |
| unittest | Yes | No | No | Yes | Yes |
| Runtime dependencies | None | 5 (executing, asttokens, rich, pytest, typing-extensions) | pytest | pytest plus 2, and extras installed by default | None |
| Source rewriting | Regex over a line range | Offset edits through asttokens, then optional black | n/a | Rewrites the whole file | Offset edits through stdlib `ast` |

What is not new, and we should say so:

- Inline values that are real Python values, rewritten in place with formatting kept. inline-snapshot does this well.
- Finding the running call precisely. inline-snapshot keys on `(code object, f_lasti)` and uses `executing`. We use the same idea through stdlib `co_positions`.
- Approving later without a rerun. ApprovalTests leaves `.received` files on disk and writes an approval script.
- Pluggable serializers, sorted output, cycle limits, and path matchers. syrupy has them.
- Detecting conflicting values from one call site. expecttest does it within one process.

What we found in none of them, which is where xpt differs:

1. One observation per assertion, persisted across processes, with list, show, accept, and reject for each change.
2. Stale-source detection before any write.
3. Path-based structured diffs with counts of unchanged elements.
4. A JSON interface with a schema version for every operation.
5. xdist that works, because workers never write source.
6. No runtime dependencies.

### Why not contribute to inline-snapshot instead

We considered this seriously, because inline-snapshot is mature and well designed. Two of its foundations work against our core feature:

- It builds new source in `pytest_sessionfinish` from live Python objects, with access to the test's local and global variables (`customize(value, builder, local_vars, global_vars, ...)`). Accepting later in another process needs a serialized value, and its code generation is built around the live object.
- It is pytest-only and turns itself off under xdist by design.

Changing either would be a rewrite of its core, not a pull request. If its maintainer wants the record-then-accept model upstream, contributing is better for users than a new library.

## Decisions

- **A false refusal beats a false accept.** Accept refuses when the expected argument's text changed since the run, and it hashes only that argument, not the whole file, because agents edit test files constantly. Adding an `expect()` above a call in the same function also refuses. That is cheap to fix, and a false accept writes a bug into a test.
- **Guards stay narrow.** The suspect-value rules (an exception repr, `None`, an emptied container, a new `nan`) and the flaky check fire only on values that are plainly failures or plainly nondeterministic. A false refusal costs one `--force`. A rule that fires on ordinary changes would teach agents to pass `--force` every time.
- **Recording is on by default.** An agent that must rerun pytest with a flag after a failure pays for the run xpt exists to save. The privacy cost is no worse than pytest's own failure output, `.xpt/` is gitignored on creation and pruned to five runs, and `xpt clean` deletes it.
- **One path writes source.** `pytest --expect-create`, `--expect-accept`, `xpt accept`, and the MCP tool all write through `xpt.accept` after the run, so one set of safety checks covers them. Under xdist, workers only record and the controller writes once at the end.
- **No shared write target.** Each process appends to its own JSON Lines file under `.xpt/runs/<run>/`. SQLite would buy queries xpt doesn't need and make concurrent writers its problem. JSON Lines reads with `jq` and deletes with `rm`.
- **The standard library is enough.** `co_positions()` gives the exact span of the running call and `ast` the span of each argument, so a byte-offset splice replaces only the expected argument without LibCST. The MCP server is JSON-RPC over stdio in a few hundred lines without an SDK. `xpt affected` reuses the tracer and diff instead of depending on pytest-testmon.
- **Comparison is Python's `==`.** A test passes exactly when `assert actual == expected` would, except for arrays, tensors, and pandas objects, whose `==` broadcasts. The diff only explains a failure.
- **Ignore paths are diff paths.** `ignore=['value["id"]']` takes the path exactly as a diff prints it, so an agent pastes it from the failure without translating.
- **No confirmation prompt inside the MCP accept tool.** MCP clients already ask before a tool call, and a second prompt would teach people to click through it.
- **xpt can't tell whether a value is right.** It makes the decision visible: every diff is on screen before a footer suggests an accept, a rejected value stays rejected, and `--xpt-trace` shows the changed code the failing test ran.
