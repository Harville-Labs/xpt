from dataclasses import dataclass, field
from datetime import date, time

from foreman.duration import parse_duration
from foreman.settings import with_changes


@dataclass(frozen=True)
class Job:
    name: str
    minutes: int
    skill: str
    needs: tuple[str, ...] = ()
    priority: int = 0


@dataclass(frozen=True)
class Member:
    name: str
    skills: frozenset[str]


@dataclass(frozen=True)
class Plan:
    start: date
    opens: time
    closes: time
    holidays: frozenset[date]
    buffers: dict[str, int]
    crew: tuple[Member, ...]
    jobs: dict[str, Job]


class BadPlan(Exception):
    pass


@dataclass
class Draft:
    start: date | None = None
    holidays: set[date] = field(default_factory=set)
    changes: list[tuple[str, str]] = field(default_factory=list)
    crew: list[Member] = field(default_factory=list)
    jobs: dict[str, dict[str, str]] = field(default_factory=dict)


def names(text: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in text.split(",") if name.strip())


def read_line(draft: Draft, line: str) -> None:
    word, _, rest = line.strip().partition(" ")
    if line.startswith(" "):
        if not draft.jobs:
            raise BadPlan(f"{line.strip()!r} belongs to no job.")
        draft.jobs[next(reversed(draft.jobs))][word] = rest
    elif word == "start":
        draft.start = date.fromisoformat(rest)
    elif word == "holiday":
        draft.holidays.add(date.fromisoformat(rest))
    elif word == "set":
        name, _, value = rest.partition(" ")
        draft.changes.append((name, value))
    elif word == "crew":
        name, _, skills = rest.partition(":")
        draft.crew.append(Member(name.strip(), frozenset(names(skills))))
    elif word == "job":
        if rest in draft.jobs:
            raise BadPlan(f"Job {rest} is in the plan twice.")
        draft.jobs[rest] = {}
    else:
        raise BadPlan(f"{line!r} is not a plan line.")


def make_job(name: str, fields: dict[str, str]) -> Job:
    missing = [key for key in ("takes", "skill") if key not in fields]
    if missing:
        raise BadPlan(f"Job {name} has no {' and no '.join(missing)}.")
    return Job(
        name=name,
        minutes=parse_duration(fields["takes"]),
        skill=fields["skill"],
        needs=names(fields.get("needs", "")),
        priority=int(fields.get("priority", 0)),
    )


def read_plan(text: str) -> Plan:
    draft = Draft()
    for line in text.splitlines():
        if line.strip():
            read_line(draft, line)
    if draft.start is None:
        raise BadPlan("The plan has no start date.")
    settings = with_changes(draft.changes)
    jobs = {name: make_job(name, fields) for name, fields in draft.jobs.items()}
    for job in jobs.values():
        for need in job.needs:
            if need not in jobs:
                raise BadPlan(f"Job {job.name} needs {need}, which is not in the plan.")
        if not any(job.skill in member.skills for member in draft.crew):
            raise BadPlan(f"Nobody can do {job.name}. It takes a {job.skill}.")
    return Plan(
        start=draft.start,
        opens=time.fromisoformat(settings["hours"]["open"]),
        closes=time.fromisoformat(settings["hours"]["close"]),
        holidays=frozenset(draft.holidays),
        buffers={skill: parse_duration(text) for skill, text in settings["buffer"].items()},
        crew=tuple(draft.crew),
        jobs=jobs,
    )
