import json

from helpers import make_run

from xpt_bench.agents import RunnerOutput, Usage
from xpt_bench.evaluate import Outcome
from xpt_bench.runs import Run


def test_a_run_reads_back_as_it_was_written():
    usage = Usage(test_outputs=(RunnerOutput("uv run pytest", 120),))
    run = Run("id", "ledger", "xpt", "claude:sonnet", 1, usage=usage)
    assert Run.from_dict(json.loads(run.to_json())) == run


def test_a_run_from_before_test_output_was_recorded_has_none():
    data = json.loads(make_run("xpt", 1, 100).to_json())
    del data["usage"]["test_outputs"]
    assert Run.from_dict(data).usage.test_output_chars is None


def test_solved_needs_the_projects_own_suite_and_the_hidden_checks():
    assert Outcome(suite_passed=True, oracle_passed=True).solved
    assert not Outcome(suite_passed=False, oracle_passed=True).solved
    assert not Outcome(suite_passed=True, oracle_passed=False).solved
