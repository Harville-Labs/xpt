from plans import FENCE, KITCHEN, PORCH, SHED, plan
from xpt import expect

from foreman.report import skills_report, summary, workload


def test_the_shed_in_short():
    expect(
        summary(plan(SHED)),
        {
            "jobs": 5,
            "work": "24h36m",
            "longest_chain": "23h06m",
            "critical": ["footing", "walls", "floor", "paint"],
            "done": "2026-04-08 16:06",
        },
    )


def test_the_kitchen_in_short():
    expect(
        summary(plan(KITCHEN)),
        {
            "jobs": 5,
            "work": "23h",
            "longest_chain": "17h",
            "critical": ["strip", "wiring", "ceiling", "backsplash"],
            "done": "2026-04-13 13:00",
        },
    )


def test_a_kitchen_with_slow_pipes_in_short():
    slow = KITCHEN.replace("job pipes\n  takes 6h", "job pipes\n  takes 1d")
    expect(
        summary(plan(slow)),
        {
            "jobs": 5,
            "work": "25h",
            "longest_chain": "17h",
            "critical": ["strip", "pipes", "backsplash"],
            "done": "2026-04-13 13:00",
        },
    )


def test_the_fence_in_short():
    expect(
        summary(plan(FENCE)),
        {
            "jobs": 5,
            "work": "17h06m",
            "longest_chain": "5h06m",
            "critical": ["north", "gate"],
            "done": "2026-04-13 10:06",
        },
    )


def test_the_porch_in_short():
    expect(
        summary(plan(PORCH)),
        {
            "jobs": 8,
            "work": "26h23m",
            "longest_chain": "15h",
            "critical": ["steps", "trim", "primer", "rails"],
            "done": "2026-04-20 11:23",
        },
    )


def test_who_works_on_the_shed():
    expect(
        workload(plan(SHED)),
        {
            "Ada": {"jobs": ["footing", "floor"], "work": "12h06m"},
            "Bo": {"jobs": ["walls", "roof"], "work": "9h30m"},
            "Cy": {"jobs": ["paint"], "work": "3h"},
        },
    )


def test_who_works_on_the_fence():
    expect(
        workload(plan(FENCE)),
        {
            "Gus": {"jobs": ["north", "south", "gate"], "work": "9h06m"},
            "Hal": {"jobs": ["east", "west"], "work": "8h"},
        },
    )


def test_who_works_on_the_kitchen():
    expect(
        workload(plan(KITCHEN)),
        {
            "Dee": {"jobs": ["strip", "pipes"], "work": "11h"},
            "Eli": {"jobs": ["wiring"], "work": "6h"},
            "Fay": {"jobs": ["ceiling", "backsplash"], "work": "6h"},
        },
    )


def test_skills_for_the_shed():
    expect(
        skills_report(plan(SHED)),
        [
            "carpenter: 1h30m for Bo",
            "mason: 16h for Ada, Bo",
            "painter: 3h for Cy",
            "tiler: 4h06m for Ada",
        ],
    )


def test_skills_for_the_kitchen():
    expect(
        skills_report(plan(KITCHEN)),
        [
            "electrician: 6h for Eli",
            "painter: 2h for Eli, Fay",
            "plumber: 6h for Dee",
            "tiler: 9h for Dee, Fay",
        ],
    )


def test_an_empty_plan():
    expect(
        summary(plan("start 2026-04-06\ncrew Ada: mason\n")),
        {"jobs": 0, "work": "0m", "longest_chain": "0m", "critical": [], "done": None},
    )
