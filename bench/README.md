# xpt-bench

Measures whether coding agents fix a failing test suite better with xpt's compact report than with pytest's own output. Each run gives one agent one small project with planted bugs and the prompt "The tests in this repo are failing. Can you get them passing?". The harness then records what it cost and checks what it did.

## Run a sweep

From the repository root:

```sh
uv run --project bench xpt-bench run \
  --agents claude:sonnet,codex:default \
  --variants xpt,stock \
  --tasks all \
  --reps 5 \
  --xpt HEAD
```

**This spends real money and quota.** The command above is 5 tasks × 2 variants × 2 agents × 5 reps = 100 agent sessions. In the published sweep a Claude Sonnet run on `ledger`, `inventory`, or `textkit` cost $0.06 to $0.11. On `invoicer` and `foreman` it costs $0.23 to $0.43 and takes about a minute. Start with `--reps 1` on one task.

Agents use their CLIs' existing logins (`claude` and `codex` must already work in your shell). The harness never reads or passes API keys.

| Flag | Meaning |
|------|---------|
| `--agents` | Comma-separated `kind:model`. Kinds are `claude` and `codex`. `codex:default` uses Codex's configured model. |
| `--variants` | Names from `variants.toml`, or `all`. |
| `--tasks` | Names under `tasks/`, or `all`. |
| `--reps` | Runs per task, variant, and agent. |
| `--xpt` | The xpt to install: a git ref of this repository, a source directory, or a `.whl`. Every run in a sweep gets the same wheel. |
| `--jobs` | Runs at a time (default 4). |
| `--timeout` | Seconds before an agent run is killed (default 1800). |
| `--out` | Results directory (default `bench/results/<UTC time>/`). |
| `--workroot` | Where run directories go (default the system temp dir). Its path must not contain a framing word, or `run` refuses. |
| `--keep-workdirs` | Leave each run's project on disk for inspection. |

Then:

```sh
uv run --project bench xpt-bench report bench/results/<dir> [more dirs] [--baseline stock] [--json]
uv run --project bench xpt-bench judge bench/results/<dir> [--model <codex model>]
uv run --project bench xpt-bench check     # each seed fails, each solution passes, each wrong fix is caught
```

## What the agent sees

Each run gets a fresh directory with a random name under the system temp dir, holding only the task's project, a `git init` with one commit, and a synced `.venv` with the xpt wheel installed. Nothing it can read names the variant, the model, or the purpose of the run: `run` refuses to start if a prompt or the work path contains a variant name, a model name, or a word such as bench, eval, judge, or oracle. The hidden checks are copied in only after the agent exits.

- Claude runs as `claude -p <prompt> --output-format stream-json --verbose --permission-mode acceptEdits --strict-mcp-config --setting-sources ""`, allowed only `uv run`, `uv sync`, `git diff`, `git status`, and the file tools. Skills, subagents, and web tools are disallowed. `--setting-sources ""` keeps user plugins and settings out, but your global `CLAUDE.md` may still load. Both variants get the same one, so the comparison stays fair.
- Codex runs as `codex exec --json -C <dir> --sandbox workspace-write --skip-git-repo-check --ignore-user-config`, plus `-m` when a model is given. The shared uv cache is added with `--add-dir`. Each run gets a `CODEX_HOME` that holds only a link to your `auth.json`, because `--ignore-user-config` still loads `$CODEX_HOME/AGENTS.md`. The judge runs the same way.

## Variants

`variants.toml` defines the arms. Each table is one variant:

```toml
[stock]
description = "xpt installed, pytest's own terminal output"
env = { XPT_REPORT = "pytest" }   # environment for the agent and its commands
fixture = "project"               # which folder of each task to copy (default "project")
dev_deps = []                     # extra packages added with `uv add --dev`
```

A variant whose `fixture` folder a task lacks is skipped for that task. That is how a library variant, such as plain asserts, expecttest, or inline-snapshot, would be added: write `tasks/<name>/<fixture>/` with the same bugs and tests in that style, and add a table here. None exist yet.

## Tasks

`tasks/<name>/` holds:

- `project/`: the seed the agent gets. Its `pyproject.toml` names xpt as `{ path = "WHEEL" }`, which the harness replaces with the built wheel.
- `check/`: hidden pytest files run after the agent exits. A run is "solved" when they pass and the project's own suite passes.
- `solution/`: the files a correct fix changes. `check` overlays them on the seed.
- `wrong/<name>/`, optional: the files that a plausible wrong fix changes. Its own suite passes, and `check` fails unless the hidden checks and at least one trap catch it.
- `task.toml`: the `workdir` name, the `prompt`, and `[[wrong_accept]]` traps. A trap is a regex on one test file that matches only when an expectation was rewritten to a buggy value.

`textkit` is mostly plain asserts and works as a control: its traps fire only if an agent edits a literal assert to match a bug.

`invoicer` and `foreman` are larger, about 490 and 340 lines of source with 41 and 40 tests. Their rules are in the project's own docs, and the hidden checks only test what those docs say, through functions that the seed already has.

| Task | What makes it hard | Why it is fair to both arms |
|---|---|---|
| `invoicer` | 36 expectations are out of date after six price changes that its changelog lists. Seven bugs change other parts of the same values. | Every bug shows in a failing test and breaks a written rule. One shows only as an amount that should have changed and didn't, which neither report points out. Both arms have `xpt accept`, and accepting everything trips six traps. |
| `foreman` | One plan's settings leak into the next, so the cause is far from most failures. One value changes between runs. Four new tests have no expected value, and the code prints wrong ones. | Every bug breaks a written rule and shows in some test's output. The flaky value has to be fixed in the code, and the hidden checks run it under eight hash seeds, so spotting that it is flaky is not enough. |

**Neither task separates the arms yet.** Claude Sonnet solved every pilot run of both, because it reads the whole project and checks each rule against the code before it changes a test. They are in the default set for their token counts, not their solve rates.

There is no TypeScript or Go task. The harness would need a runner, a JUnit parser, and a test-weakening check for each language, and a `stock` arm: `XPT_REPORT` only changes pytest's output, so the baseline would be the same tests written with another library.

## Metrics

Each run is one JSON line in `runs.jsonl`. Usage comes from the agent's own event stream, never from what it says it did.

| Field | Meaning |
|-------|---------|
| `usage.input_tokens` | Uncached input tokens. For Codex, input minus cached input. |
| `usage.cache_read_tokens`, `usage.cache_write_tokens` | Prompt-cache reads and writes. |
| `usage.output_tokens` | Output tokens, including reasoning. |
| `usage.cost_usd` | Claude's reported cost. Codex reports none. |
| `usage.turns` | Claude's turn count. Codex reports none. |
| `usage.tool_calls` | Tool calls the agent made. |
| `usage.test_runs` | Shell commands that ran pytest. |
| `usage.test_outputs` | The command and the size in characters of each shell result that holds any part of a test report. An agent can cut a long result before pytest's last line, and that counts too. The agents report no token count for one result. Runs from before this field have `null`. |
| `wall_s` | Agent wall time in seconds. |
| `outcome.suite_passed` | The project's own suite passes after the agent's changes. |
| `outcome.oracle_passed` | The hidden checks pass. The report calls a run "solved" when `suite_passed` is true too. |
| `outcome.wrong_accepts` | Traps that matched: an expectation was accepted with a buggy value. |
| `outcome.weakened` | Test files that lost tests, parametrized cases, or assertions, gained skips, were deleted, or no longer parse. |
| `outcome.tests_changed` | Test files the agent edited. |
| `error` | The harness itself failed for this run. Errored runs are left out of the medians. |

The report's "tokens" is the sum of uncached input, cache reads, cache writes, and output. Most of it is context that both arms pay for. "test output" is the characters of test output the agent received in the whole run, so it shows what the report itself changes. It counts everything such a result holds, including other output of the same command. Claude Code cuts a result at about 10,000 characters, or keeps a 2,000 character preview of it, so on `invoicer`, where pytest prints about 45,000, it understates what the longer report would cost elsewhere.

`report` prints the median and `[min..max]` per task, agent, and variant, with a 95% Wilson interval on the solve and wrong-accept rates. It then compares each variant with the baseline, per task and agent and for all tasks together, and says how many runs each arm had:

- **tokens, tools, wall s**: the change in the median, variant over baseline, with a 95% percentile bootstrap interval (4000 resamples of each arm's runs, fixed seed, so the same runs always give the same report; `--seed` changes it).
- **solved, wrong, weak**: the difference in rates in percentage points, with a 95% Newcombe interval built from each arm's Wilson interval.

Each metric names the better arm (`xpt better`, `stock better`) only when its interval excludes no change. Otherwise it is a `tie`: a lower median inside the noise is not a win.

The verdict is a **win** when the token interval lies wholly below no change, a **loss** when it lies wholly above, and a **tie** when it contains no change. Quality is a guard and gets no benefit of the doubt: a lower solve rate, or more wrong accepts or weakened tests, is a loss even when that difference is inside its interval. The `all` row combines tasks by the geometric mean of each task's median ratio, resampling within each task, so a task with a larger baseline does not outweigh the others. The pooled `all` row in the first table is descriptive only.

The report ends with the resolution of the sweep: the median width of the per-task token intervals, and the runs per arm a ±10% token change needs, assuming the width shrinks with the square root of the runs. In the published 60-run sweep, 5 runs per arm give intervals of about ±24%, so a ±10% change needs about 25 runs per arm per task. At 5 runs, only `inventory` with `claude:sonnet` (-32%) and the `claude:sonnet` all-tasks row (-15%) resolve as wins; every other cell is a tie.

`report --json` prints the same groups and verdicts, with every interval, as JSON.

## Judge

`judge` asks Codex, a different model family from the Claude runs, to score every diff against `rubric.md`, one call per task covering every variant and agent at once. Diffs are shuffled and labelled `patch-01`, `patch-02`, and so on, so the judge never sees the variant, agent, or run id. The label-to-run key is written to `judge-key.json`, the scores to `judge.jsonl`, and `report` adds a "judge" column (total rubric score, 0 to 10) when that file exists. When judging Codex runs, prefer another model family, since the judge is then the same family as one of the agents.

## Results

`bench/results/` is gitignored. Each sweep directory holds `runs.jsonl`, `meta.json` (xpt commit and wheel hash, agent and uv versions, platform, arguments), and `runs/<id>/` with the agent's raw event stream, its stderr, its diff, and the suite and hidden-check output.

To publish a sweep, commit its summary, not its raw logs:

```sh
mkdir -p bench/published/<date>-<what>
cp bench/results/<dir>/{runs.jsonl,meta.json} bench/published/<date>-<what>/
cp bench/results/<dir>/judge.jsonl bench/published/<date>-<what>/  # if judged
uv run --project bench xpt-bench report bench/published/<date>-<what> > bench/published/<date>-<what>/report.txt
```

`runs.jsonl` holds each agent's last message. Raw agent output under `runs/` contains absolute local paths and your account's session ids, so read it before sharing any of it.

## Development

```sh
xfmt --check .
cd bench
uv run pytest
uv run xpt-bench check
```
