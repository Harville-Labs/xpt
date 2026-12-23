import json
import re

import pytest

LOOP = """\
from xpt import expect

def test_loop():
    for i in range(3):
        expect(i, 9)
"""

SEVERAL = """\
from xpt import expect

def test_several():
    expect(1, 2)
    expect("b", "c")
    [][0]
"""


def report(result: pytest.RunResult) -> list[str]:
    lines = [re.sub(r" in \d+\.\d\ds", "", line) for line in result.stdout.lines]
    start = next(i for i, line in enumerate(lines) if line.startswith("FAILED"))
    return lines[start:]


def test_one_run_reports_every_failed_expect_and_the_error_after_them(pytester: pytest.Pytester):
    pytester.makepyfile(test_a=SEVERAL)
    assert report(pytester.runpytest()) == [
        "FAILED test_a.py::test_several  test_a.py:4",
        "  > expect(1, 2)",
        "  24f1  mismatch",
        "  value: 2 -> 1",
        "  1 changed, 0 unchanged",
        "  accept: xpt accept 24f1",
        "  then test_a.py:5",
        '  > expect("b", "c")',
        "  b855  mismatch",
        '  value: "c" -> "b"',
        "  1 changed, 0 unchanged",
        "  accept: xpt accept b855",
        "  then test_a.py:6",
        "  > [][0]",
        "  IndexError: list index out of range",
        "1 failed. Next: xpt accept 24f1 b855",
    ]


def test_values_that_differ_between_loop_iterations_conflict_in_one_run(pytester: pytest.Pytester):
    pytester.makepyfile(test_a=LOOP)
    lines = report(pytester.runpytest())
    assert [line for line in lines if "value:" in line or "  conflict" in line] == [
        "  1e62  conflict",
        "  value: 9 -> 0",
        "  also: value: 9 -> 1",
        "  also: value: 9 -> 2",
    ]
    assert lines[-1] == "1 failed. Next: xpt failures"


@pytest.mark.parametrize("cases", ["1, 2", "2, 1"])
def test_a_loop_whose_other_cases_pass_conflicts_instead_of_offering_a_value(
    pytester: pytest.Pytester, cases: str
):
    pytester.makepyfile(
        f"from xpt import expect\n\ndef test_a():\n    for n in [{cases}]:\n        expect(n, 1)\n"
    )
    lines = report(pytester.runpytest())
    assert "calls disagree on the actual value. test_a_" in "\n".join(lines)
    assert lines[-1] == "1 failed. Next: xpt failures"


def test_a_tolerance_lets_one_value_suit_passing_and_failing_cases(pytester: pytest.Pytester):
    path = pytester.makepyfile(
        "from xpt import expect\n\ndef test_a():\n"
        "    for n in [1.05, 1.15]:\n        expect(n, 1.0, atol=0.12)\n"
    )
    pytester.runpytest("--expect-stop")
    assert pytester.run("xpt", "accept", "--all").ret == 0
    assert "expect(n, 1.15, atol=0.12)" in path.read_text()
    pytester.runpytest().assert_outcomes(passed=1)


def test_expect_create_fills_every_missing_value_of_a_test_in_one_run(pytester: pytest.Pytester):
    path = pytester.makepyfile(
        "from xpt import expect\n\ndef test_a():\n    expect(1)\n    expect('b')\n"
    )
    pytester.runpytest("--expect-create")
    assert "expect(1, 1)" in path.read_text()
    assert "expect('b', \"b\")" in path.read_text()
    pytester.runpytest().assert_outcomes(passed=1)


def test_keyed_loop_is_filled_in_one_run(pytester: pytest.Pytester):
    path = pytester.makepyfile(
        "from xpt import expect\n\n"
        "def test_a():\n    for n in (1, 2):\n        expect(n * 2, key=n)\n"
    )
    pytester.runpytest("--expect-create")
    assert "expect(n * 2, {1: 2, 2: 4}, key=n)" in path.read_text()


def test_expect_stop_ends_the_test_at_its_first_failure(pytester: pytest.Pytester):
    pytester.makepyfile(test_a=SEVERAL)
    assert not any("then" in line for line in report(pytester.runpytest("--expect-stop")))


def test_an_endless_loop_of_failures_still_ends(pytester: pytest.Pytester):
    pytester.makepyfile(
        "from xpt import expect\n\ndef test_a():\n    while True:\n        expect(1, 2)\n"
    )
    pytester.runpytest().assert_outcomes(failed=1)


def test_a_skip_after_a_failed_expect_does_not_hide_the_failure(pytester: pytest.Pytester):
    pytester.makepyfile(
        "import pytest\nfrom xpt import expect\n\n"
        "def test_a():\n    expect(1, 2)\n    pytest.skip('later')\n"
    )
    pytester.runpytest().assert_outcomes(failed=1)


def test_pytests_own_report_names_every_failed_expect(pytester: pytest.Pytester):
    pytester.makepyfile(test_a=SEVERAL)
    text = pytester.runpytest("--xpt-report=pytest").stdout.str()
    assert "test_a.py:4: ExpectationFailed" in text
    assert "value: 2 -> 1" in text
    assert 'value: "c" -> "b"' in text
    assert "IndexError: list index out of range" in text


def test_hypothesis_still_shrinks_a_failing_expect(pytester: pytest.Pytester):
    pytester.makepyfile(
        "from hypothesis import given, strategies as st\nfrom xpt import expect\n\n"
        "@given(st.integers())\ndef test_a(n):\n    expect(n < 7, True)\n"
    )
    text = pytester.runpytest("--xpt-report=pytest").stdout.str()
    assert re.search(r"n=7\b", text)


def test_json_report_holds_the_rest_of_a_tests_failures(pytester: pytest.Pytester):
    pytester.makepyfile(test_a=SEVERAL)
    pytester.runpytest("--xpt-json", "r.json", "-p", "xdist", "-n", "1")
    [failure] = json.loads((pytester.path / "r.json").read_text())["failures"]
    assert [w["line"] for w in failure["rest"]] == [5, 6]
    assert failure["rest"][0]["group"]["status"] == "mismatch"


def test_each_failed_subtest_shows_its_own_assertion(pytester: pytest.Pytester):
    pytest.importorskip("_pytest.subtests")
    pytester.makepyfile(
        test_a="""\
        def test_sub(subtests):
            for i in range(2):
                with subtests.test(i=i):
                    assert {"n": i} == {"n": 5}
            with subtests.test("other"):
                assert [1] == [2]
        """
    )
    assert report(pytester.runpytest()) == [
        "FAILED test_a.py::test_sub (i=0)  test_a.py:4",
        '  > assert {"n": i} == {"n": 5}',
        '  value["n"]: left 0, right 5',
        "  1 changed, 0 unchanged",
        '  also fails: test_a.py::test_sub (i=1)  value["n"]: left 1, right 5',
        "FAILED test_a.py::test_sub [other]  test_a.py:6",
        "  > assert [1] == [2]",
        "  value[0]: left 1, right 2",
        "  1 changed, 0 unchanged",
        "FAILED test_a.py::test_sub  test_a.py:1",
        "  contains 3 failed subtests",
        "4 failed.",
    ]
