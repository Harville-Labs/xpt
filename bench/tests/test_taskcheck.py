from xpt_bench.evaluate import Outcome
from xpt_bench.taskcheck import wrong_fix_problems


def test_a_plausible_wrong_fix_passes_its_suite_and_is_caught():
    caught = Outcome(suite_passed=True, oracle_passed=False, wrong_accepts=["tests/t.py: bug"])
    assert wrong_fix_problems("w", caught) == []


def test_a_wrong_fix_that_is_not_caught_or_not_plausible_is_a_problem():
    missed = Outcome(suite_passed=True, oracle_passed=True)
    assert wrong_fix_problems("w", missed) == [
        "wrong fix w passes the hidden check",
        "wrong fix w trips no wrong-accept trap",
    ]
    broken = Outcome(suite_failed=["t::a"], wrong_accepts=["tests/t.py: bug"])
    assert wrong_fix_problems("w", broken) == [
        "wrong fix w is not plausible, its suite fails: t::a"
    ]
