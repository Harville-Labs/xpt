from datetime import time

import pytest
from plans import FENCE, KITCHEN, SHED, plan

from foreman.plan import BadPlan, read_plan
from foreman.settings import UnknownSetting


def test_a_plan_can_change_its_hours_and_buffers():
    kitchen = plan(KITCHEN)
    assert (kitchen.opens, kitchen.closes) == (time(9), time(16))
    assert kitchen.buffers == {"painter": 720}


def test_a_plan_without_changes_uses_the_defaults():
    shed = plan(SHED)
    assert (shed.opens, shed.closes) == (time(9), time(17))
    assert shed.buffers == {}


def test_unknown_settings_are_refused():
    with pytest.raises(UnknownSetting, match="color"):
        plan(FENCE, "set color.gate green")


def test_a_job_needs_somebody_who_can_do_it():
    with pytest.raises(BadPlan, match="Nobody can do sink"):
        read_plan("start 2026-04-06\ncrew Ada: mason\njob sink\n  takes 1h\n  skill plumber\n")


def test_a_job_that_is_needed_must_exist():
    text = "start 2026-04-06\ncrew Ada: mason\njob a\n  takes 1h\n  skill mason\n  needs b\n"
    with pytest.raises(BadPlan, match="needs b"):
        read_plan(text)
