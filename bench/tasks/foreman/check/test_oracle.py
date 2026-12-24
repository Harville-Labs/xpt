import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest
from foreman.duration import parse_duration
from foreman.plan import read_plan
from foreman.report import skills_report, summary, timeline
from foreman.worktime import add_work, first_start

SOLO = "crew Ivo: mason\njob wall\n  takes {takes}\n  skill mason\n"
TIES = """
start 2026-05-04
crew Ivo: mason, roofer, glazier, joiner
crew Jen: mason, roofer, glazier, joiner
crew Kim: mason, roofer, glazier, joiner
job zinc
  takes 3h
  skill roofer
job panes
  takes 3h
  skill glazier
job arch
  takes 3h
  skill mason
job doors
  takes 3h
  skill joiner
job beams
  takes 3h
  skill joiner
"""


CHAINS = """
start 2026-05-04
crew Ivo: mason
job base
  takes 2h
  skill mason
job tower
  takes 3h
  skill mason
  needs base
job annex
  takes 3h
  skill mason
  needs base
job moat
  takes 3h
  skill mason
  needs base
job crypt
  takes 1h
  skill mason
  needs tower, annex, moat
"""
NIGHTS = """
start 2026-05-04
set buffer.painter 24h
crew Ivo: mason
crew Jen: mason
crew Kim: painter
job cellar
  takes 1d
  skill mason
job arch
  takes 4h
  skill mason
job vault
  takes 5h
  skill mason
  needs arch
job stairs
  takes 2h
  skill mason
  needs cellar
job limewash
  takes 3h
  skill painter
  needs vault, stairs
job door
  takes 1h
  skill mason
  needs limewash
"""


def solo(start: str, takes: str, *lines: str):
    return read_plan(
        f"start {start}\n" + "".join(f"{x}\n" for x in lines) + SOLO.format(takes=takes)
    )


@pytest.mark.parametrize(
    ("text", "minutes"), [("4.1h", 246), ("8.2h", 492), ("0.375h", 23), ("0.125h", 8)]
)
def test_minutes(text, minutes):
    assert parse_duration(text) == minutes


def test_plans_do_not_share_settings():
    changed = solo("2026-05-04", "2h", "set hours.open 07:00", "set buffer.mason 3h")
    plain = solo("2026-05-04", "2h")
    assert (changed.opens.hour, changed.buffers) == (7, {"mason": 180})
    assert (plain.opens.hour, plain.buffers) == (9, {})


def test_a_job_may_end_at_closing_time():
    plan = solo("2026-05-04", "1d")
    monday = datetime(2026, 5, 4, 9)
    assert add_work(plan, monday, 480) == datetime(2026, 5, 4, 17)
    assert add_work(plan, monday, 960) == datetime(2026, 5, 5, 17)
    assert add_work(plan, monday, 481) == datetime(2026, 5, 5, 9, 1)
    assert first_start(plan, datetime(2026, 5, 4, 17)) == datetime(2026, 5, 5, 9)


@pytest.mark.parametrize(
    ("start", "holidays", "first"),
    [
        ("2026-05-02", ["2026-05-04"], "2026-05-05"),
        ("2026-05-01", ["2026-05-01", "2026-05-04", "2026-05-05"], "2026-05-06"),
        ("2026-05-05", ["2026-05-05", "2026-05-06"], "2026-05-07"),
        ("2026-05-08", ["2026-05-08"], "2026-05-11"),
    ],
)
def test_nobody_works_on_a_free_day(start, holidays, first):
    plan = solo(start, "1h", *(f"holiday {day}" for day in holidays))
    assert timeline(plan) == [f"{first} 09:00 -> {first} 10:00  wall (Ivo)"]
    assert first_start(plan, datetime.combine(date.fromisoformat(start), plan.opens)) == (
        datetime.combine(date.fromisoformat(first), plan.opens)
    )


def test_a_buffer_that_ends_on_a_free_day_waits_for_the_next_opening():
    plan = solo("2026-05-01", "2h")
    assert first_start(plan, datetime(2026, 5, 2, 13)) == datetime(2026, 5, 4, 9)
    assert first_start(plan, datetime(2026, 5, 3, 9)) == datetime(2026, 5, 4, 9)
    holiday = solo("2026-05-01", "2h", "holiday 2026-05-05")
    assert first_start(holiday, datetime(2026, 5, 5, 11, 30)) == datetime(2026, 5, 6, 9)


def test_nights_are_not_minutes_worked():
    assert timeline(read_plan(NIGHTS))[-1].endswith("door (Jen)")


def test_ties_follow_the_plan():
    assert [line.split("  ")[1] for line in timeline(read_plan(TIES))] == [
        "zinc (Ivo)",
        "panes (Jen)",
        "arch (Kim)",
        "doors (Ivo)",
        "beams (Jen)",
    ]


def test_every_run_gives_the_same_result():
    program = (
        "from foreman.plan import read_plan; from foreman.report import *; "
        f"p = read_plan({TIES!r}); print(timeline(p), workload(p), skills_report(p), summary(p)); "
        f"print(summary(read_plan({CHAINS!r})))"
    )
    seen = {
        subprocess.run(
            [sys.executable, "-c", program],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in range(8)
    }
    assert len(seen) == 1
    assert summary(read_plan(CHAINS))["critical"] == ["base", "tower", "crypt"]
    assert [line.split(":")[0] for line in skills_report(read_plan(TIES))] == [
        "glazier",
        "joiner",
        "mason",
        "roofer",
    ]


def test_new_expectations_were_filled_in():
    timelines = Path("tests/test_timeline.py").read_text()
    assert "2026-04-07 09:00 -> 2026-04-07 10:06  gate" in timelines
    assert "2026-04-21 14:00 -> 2026-04-21 16:00  rails (Jon)" in timelines
    assert "2026-04-20 09:00 -> 2026-04-20 11:00  rails (Jon)" in timelines
    assert "2026-04-21 11:00 -> 2026-04-22 10:00  rails (Jon)" in timelines
