from foreman.report import timeline
from plans import FENCE, KITCHEN, PORCH, SHED, plan
from xpt import expect


def test_the_shed():
    expect(
        timeline(plan(SHED)),
        [
            "2026-04-06 09:00 -> 2026-04-06 17:00  footing (Ada)",
            "2026-04-07 09:00 -> 2026-04-07 17:00  walls (Bo)",
            "2026-04-08 09:00 -> 2026-04-08 10:30  roof (Bo)",
            "2026-04-08 09:00 -> 2026-04-08 13:06  floor (Ada)",
            "2026-04-08 13:06 -> 2026-04-08 16:06  paint (Cy)",
        ],
    )


def test_the_kitchen():
    expect(
        timeline(plan(KITCHEN)),
        [
            "2026-04-09 09:00 -> 2026-04-09 14:00  strip (Dee)",
            "2026-04-09 14:00 -> 2026-04-10 13:00  pipes (Dee)",
            "2026-04-09 14:00 -> 2026-04-10 13:00  wiring (Eli)",
            "2026-04-10 13:00 -> 2026-04-10 15:00  ceiling (Fay)",
            "2026-04-13 09:00 -> 2026-04-13 13:00  backsplash (Fay)",
        ],
    )


def test_the_fence():
    expect(
        timeline(plan(FENCE)),
        [
            "2026-04-10 09:00 -> 2026-04-10 13:00  north (Gus)",
            "2026-04-10 09:00 -> 2026-04-10 13:00  east (Hal)",
            "2026-04-10 13:00 -> 2026-04-10 17:00  south (Gus)",
            "2026-04-10 13:00 -> 2026-04-10 17:00  west (Hal)",
            "2026-04-13 09:00 -> 2026-04-13 10:06  gate (Gus)",
        ],
    )


def test_a_shed_with_a_holiday_on_tuesday():
    expect(
        timeline(plan(SHED, "holiday 2026-04-07")),
        [
            "2026-04-06 09:00 -> 2026-04-06 17:00  footing (Ada)",
            "2026-04-08 09:00 -> 2026-04-08 17:00  walls (Bo)",
            "2026-04-09 09:00 -> 2026-04-09 10:30  roof (Bo)",
            "2026-04-09 09:00 -> 2026-04-09 13:06  floor (Ada)",
            "2026-04-09 13:06 -> 2026-04-09 16:06  paint (Cy)",
        ],
    )


def test_a_shed_with_short_days():
    expect(
        timeline(plan(SHED, "set hours.open 10:00", "set hours.close 15:00")),
        [
            "2026-04-06 10:00 -> 2026-04-07 13:00  footing (Ada)",
            "2026-04-07 13:00 -> 2026-04-09 11:00  walls (Bo)",
            "2026-04-09 11:00 -> 2026-04-09 12:30  roof (Bo)",
            "2026-04-09 11:00 -> 2026-04-10 10:06  floor (Ada)",
            "2026-04-10 10:06 -> 2026-04-10 13:06  paint (Cy)",
        ],
    )


def test_a_shed_with_mortar_that_dries():
    expect(
        timeline(plan(SHED, "set buffer.mason 20h")),
        [
            "2026-04-06 09:00 -> 2026-04-06 17:00  footing (Ada)",
            "2026-04-07 13:00 -> 2026-04-08 13:00  walls (Bo)",
            "2026-04-09 09:00 -> 2026-04-09 10:30  roof (Bo)",
            "2026-04-09 09:00 -> 2026-04-09 13:06  floor (Ada)",
            "2026-04-09 13:06 -> 2026-04-09 16:06  paint (Cy)",
        ],
    )


def test_the_west_side_first():
    urgent = FENCE.replace("job west\n", "job west\n  priority 2\n")
    expect(
        timeline(plan(urgent)),
        [
            "2026-04-10 09:00 -> 2026-04-10 13:00  north (Hal)",
            "2026-04-10 09:00 -> 2026-04-10 13:00  west (Gus)",
            "2026-04-10 13:00 -> 2026-04-10 17:00  east (Gus)",
            "2026-04-10 13:00 -> 2026-04-10 17:00  south (Hal)",
            "2026-04-13 09:00 -> 2026-04-13 10:06  gate (Gus)",
        ],
    )


def test_a_fence_over_easter():
    easter = FENCE.replace("2026-04-10", "2026-04-02")
    expect(
        timeline(plan(easter, "holiday 2026-04-03", "holiday 2026-04-06")),
        [
            "2026-04-02 09:00 -> 2026-04-02 13:00  north (Gus)",
            "2026-04-02 09:00 -> 2026-04-02 13:00  east (Hal)",
            "2026-04-02 13:00 -> 2026-04-02 17:00  south (Gus)",
            "2026-04-02 13:00 -> 2026-04-02 17:00  west (Hal)",
            "2026-04-07 09:00 -> 2026-04-07 10:06  gate (Gus)",
        ],
    )


def test_a_kitchen_over_a_long_weekend():
    expect(
        timeline(plan(KITCHEN, "holiday 2026-04-13", "holiday 2026-04-14")),
        [
            "2026-04-09 09:00 -> 2026-04-09 14:00  strip (Dee)",
            "2026-04-09 14:00 -> 2026-04-10 13:00  pipes (Dee)",
            "2026-04-09 14:00 -> 2026-04-10 13:00  wiring (Eli)",
            "2026-04-10 13:00 -> 2026-04-10 15:00  ceiling (Fay)",
            "2026-04-15 09:00 -> 2026-04-15 13:00  backsplash (Fay)",
        ],
    )


def test_the_porch():
    expect(
        timeline(plan(PORCH)),
        [
            "2026-04-16 09:00 -> 2026-04-16 13:00  frame (Jon)",
            "2026-04-16 09:00 -> 2026-04-16 17:00  steps (Ivy)",
            "2026-04-16 13:00 -> 2026-04-17 10:00  beams (Jon)",
            "2026-04-17 09:00 -> 2026-04-17 11:00  trim (Ivy)",
            "2026-04-17 11:00 -> 2026-04-17 14:00  primer (Kim)",
            "2026-04-20 09:00 -> 2026-04-20 11:00  rails (Jon)",
            "2026-04-20 09:00 -> 2026-04-20 11:00  gate (Ivy)",
            "2026-04-20 11:00 -> 2026-04-20 11:23  lamp (Jon)",
        ],
    )


def test_a_porch_with_a_holiday_on_friday():
    expect(
        timeline(plan(PORCH, "holiday 2026-04-17")),
        [
            "2026-04-16 09:00 -> 2026-04-16 13:00  frame (Jon)",
            "2026-04-16 09:00 -> 2026-04-16 17:00  steps (Ivy)",
            "2026-04-16 13:00 -> 2026-04-20 10:00  beams (Jon)",
            "2026-04-20 09:00 -> 2026-04-20 11:00  trim (Ivy)",
            "2026-04-20 11:00 -> 2026-04-20 14:00  primer (Kim)",
            "2026-04-21 14:00 -> 2026-04-21 16:00  rails (Jon)",
            "2026-04-21 14:00 -> 2026-04-21 16:00  gate (Ivy)",
            "2026-04-21 16:00 -> 2026-04-21 16:23  lamp (Jon)",
        ],
    )


def test_a_porch_with_long_jobs():
    expect(
        timeline(plan(PORCH.replace("takes 2h", "takes 7h"))),
        [
            "2026-04-16 09:00 -> 2026-04-16 13:00  frame (Jon)",
            "2026-04-16 09:00 -> 2026-04-16 17:00  steps (Ivy)",
            "2026-04-17 09:00 -> 2026-04-17 14:00  beams (Ivy)",
            "2026-04-17 09:00 -> 2026-04-17 16:00  trim (Jon)",
            "2026-04-17 16:00 -> 2026-04-20 11:00  primer (Kim)",
            "2026-04-21 11:00 -> 2026-04-22 10:00  rails (Jon)",
            "2026-04-21 11:00 -> 2026-04-22 10:00  gate (Ivy)",
            "2026-04-22 10:00 -> 2026-04-22 10:23  lamp (Jon)",
        ],
    )
