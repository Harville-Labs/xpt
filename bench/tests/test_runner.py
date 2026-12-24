import json
from pathlib import Path

import pytest

from xpt_bench import runner
from xpt_bench.catalog import AgentSpec, Task, Variant
from xpt_bench.runner import Job, Sweep, sweep
from xpt_bench.runs import RUNS_FILE, Run
from xpt_bench.workspace import WorkspaceError


def test_a_run_that_raises_is_recorded_and_the_other_runs_go_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def execute(job: Job, sweep: Sweep) -> Run:
        if job.rep == 1:
            raise WorkspaceError("no wheel")
        return runner.blank(job)

    monkeypatch.setattr(runner, "execute", execute)
    task = Task("ledger", tmp_path, "ledger", "fix it", ())
    variant = Variant(name="xpt", description="with xpt")
    jobs = [Job(task, variant, AgentSpec("claude", "haiku"), rep) for rep in (1, 2)]
    settings = Sweep(tmp_path, tmp_path, tmp_path, tmp_path, [], 1, False, None)
    runs = sweep(jobs, settings, 1)
    assert {run.rep: run.error for run in runs} == {1: "WorkspaceError: no wheel", 2: None}
    written = [json.loads(line) for line in (tmp_path / RUNS_FILE).read_text().splitlines()]
    assert {run["rep"] for run in written} == {1, 2}
