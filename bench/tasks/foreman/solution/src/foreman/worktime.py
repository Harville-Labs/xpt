from datetime import date, datetime, timedelta

from foreman.plan import Plan

SATURDAY = 5


def is_working_day(plan: Plan, day: date) -> bool:
    return day.weekday() < SATURDAY and day not in plan.holidays


def next_opening(plan: Plan, day: date) -> datetime:
    while not is_working_day(plan, day):
        day += timedelta(days=1)
    return datetime.combine(day, plan.opens)


def first_start(plan: Plan, moment: datetime) -> datetime:
    opening = next_opening(plan, moment.date())
    if moment <= opening:
        return opening
    if moment.time() >= plan.closes:
        return next_opening(plan, moment.date() + timedelta(days=1))
    return moment


def add_work(plan: Plan, start: datetime, minutes: int) -> datetime:
    left = timedelta(minutes=minutes)
    moment = first_start(plan, start)
    while True:
        closing = datetime.combine(moment.date(), plan.closes)
        if moment + left <= closing:
            return moment + left
        left -= closing - moment
        moment = next_opening(plan, moment.date() + timedelta(days=1))
