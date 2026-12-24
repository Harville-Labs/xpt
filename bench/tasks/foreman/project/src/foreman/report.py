from datetime import datetime

from foreman.chains import chain_minutes, critical_chain
from foreman.duration import show_duration
from foreman.plan import Plan
from foreman.schedule import Task, make_schedule


def stamp(moment: datetime) -> str:
    return f"{moment:%Y-%m-%d %H:%M}"


def timeline(plan: Plan) -> list[str]:
    return [
        f"{stamp(task.start)} -> {stamp(task.end)}  {task.job.name} ({task.member})"
        for task in make_schedule(plan)
    ]


def workload(plan: Plan) -> dict[str, dict]:
    tasks = make_schedule(plan)
    return {
        member.name: {
            "jobs": [task.job.name for task in tasks if task.member == member.name],
            "work": show_duration(
                sum(task.job.minutes for task in tasks if task.member == member.name)
            ),
        }
        for member in plan.crew
    }


def skills_report(plan: Plan) -> list[str]:
    lines = []
    for skill in sorted({job.skill for job in plan.jobs.values()}):
        people = [member.name for member in plan.crew if skill in member.skills]
        minutes = sum(job.minutes for job in plan.jobs.values() if job.skill == skill)
        lines.append(f"{skill}: {show_duration(minutes)} for {', '.join(people)}")
    return lines


def _last_end(tasks: list[Task]) -> str | None:
    return stamp(max(task.end for task in tasks)) if tasks else None


def summary(plan: Plan) -> dict:
    tasks = make_schedule(plan)
    lengths = chain_minutes(plan.jobs)
    return {
        "jobs": len(tasks),
        "work": show_duration(sum(job.minutes for job in plan.jobs.values())),
        "longest_chain": show_duration(max(lengths.values(), default=0)),
        "critical": critical_chain(plan.jobs),
        "done": _last_end(tasks),
    }
