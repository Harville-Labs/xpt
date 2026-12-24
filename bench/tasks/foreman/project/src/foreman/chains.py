from collections.abc import Iterable

from foreman.plan import BadPlan, Job


def dependents(jobs: dict[str, Job]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {name: set() for name in jobs}
    for job in jobs.values():
        for need in job.needs:
            found[need].add(job.name)
    return found


def in_order(jobs: dict[str, Job]) -> list[str]:
    done: list[str] = []
    waiting = list(jobs)
    while waiting:
        ready = [name for name in waiting if all(need in done for need in jobs[name].needs)]
        if not ready:
            raise BadPlan(f"These jobs wait for each other: {', '.join(waiting)}.")
        done += ready
        waiting = [name for name in waiting if name not in ready]
    return done


def chain_minutes(jobs: dict[str, Job]) -> dict[str, int]:
    after = dependents(jobs)
    lengths: dict[str, int] = {}
    for name in reversed(in_order(jobs)):
        longest = max((lengths[later] for later in after[name]), default=0)
        lengths[name] = jobs[name].minutes + longest
    return lengths


def critical_chain(jobs: dict[str, Job]) -> list[str]:
    lengths = chain_minutes(jobs)
    after = dependents(jobs)
    chain: list[str] = []
    choices: Iterable[str] = jobs
    while choices:
        chain.append(max(choices, key=lambda name: lengths[name]))
        choices = after[chain[-1]]
    return chain
