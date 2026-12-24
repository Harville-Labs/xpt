from dataclasses import dataclass
from datetime import datetime, timedelta

from foreman.chains import chain_minutes, in_order
from foreman.plan import Job, Member, Plan
from foreman.worktime import add_work, first_start


@dataclass(frozen=True)
class Task:
    job: Job
    member: str
    start: datetime
    end: datetime


def ready_at(plan: Plan, job: Job, tasks: dict[str, Task]) -> datetime:
    moments = [datetime.combine(plan.start, plan.opens)]
    for need in job.needs:
        buffer = plan.buffers.get(plan.jobs[need].skill, 0)
        moments.append(tasks[need].end + timedelta(minutes=buffer))
    return max(moments)


def next_job(plan: Plan, tasks: dict[str, Task], lengths: dict[str, int]) -> Job:
    waiting = plan.jobs.keys() - tasks.keys()
    ready = [name for name in waiting if all(need in tasks for need in plan.jobs[name].needs)]
    return plan.jobs[min(ready, key=lambda name: (-plan.jobs[name].priority, -lengths[name]))]


def pick_member(
    plan: Plan, job: Job, ready: datetime, tasks: dict[str, Task]
) -> tuple[Member, datetime]:
    def offer(member: Member) -> tuple[datetime, int]:
        own = [task for task in tasks.values() if task.member == member.name]
        free = max((task.end for task in own), default=ready)
        return first_start(plan, max(ready, free)), sum(task.job.minutes for task in own)

    skilled = [member for member in plan.crew if job.skill in member.skills]
    chosen = min(skilled, key=offer)
    return chosen, offer(chosen)[0]


def make_schedule(plan: Plan) -> list[Task]:
    in_order(plan.jobs)
    lengths = chain_minutes(plan.jobs)
    tasks: dict[str, Task] = {}
    while len(tasks) < len(plan.jobs):
        job = next_job(plan, tasks, lengths)
        member, start = pick_member(plan, job, ready_at(plan, job, tasks), tasks)
        tasks[job.name] = Task(job, member.name, start, add_work(plan, start, job.minutes))
    order = list(plan.jobs)
    return sorted(tasks.values(), key=lambda task: (task.start, order.index(task.job.name)))
