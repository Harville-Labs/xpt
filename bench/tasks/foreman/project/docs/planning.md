# Planning

## Durations

`45m`, `2h`, `1h30m`, `2.3h` and `1d` are all fine. A day is 8 working hours. A
duration is kept in whole minutes. Half a minute rounds up, so `0.375h` is 23
minutes.

## Settings

A plan can change a setting with a line such as `set hours.close 16:00` or
`set buffer.painter 30m`. Every other setting keeps its default. Settings belong
to the plan that sets them.

| Setting | Default | Meaning |
|---|---|---|
| `hours.open` | `09:00` | when work starts |
| `hours.close` | `17:00` | when work stops |
| `buffer.<skill>` | none | time that must pass after a job of that skill before a job that needs it can start |

## Working time

Work happens between open and close on working days. Saturdays, Sundays, and the
plan's holidays are not working days. A job that doesn't fit in a day goes on at
the next opening. A job that ends exactly at closing time ends that day, at
closing time. Work that could start exactly at closing time starts at the next
opening.

A buffer is clock time, not working time. Paint dries at night and
at weekends too.

## Giving out work

Jobs are given out one at a time. A job can be given out when every job it needs
has been given out. When there is a choice, take the job:

1. with the highest `priority` (default 0),
2. then with the longest chain, which is its own duration plus the longest chain
   of the jobs that need it, buffers not counted,
3. then that comes first in the plan.

It goes to the crew member with the skill who can start it earliest. When several
can start at the same time, take the one who has worked the fewest minutes so
far, then the one who comes first in the plan. The minutes worked are the
durations of the jobs. Crew members do one job at a time and never go back to fill a gap.

## Reports

The timeline lists jobs by start, then in plan order. The critical chain starts
at the first job of the longest chain and follows it. On a tie it takes the job
that comes first in the plan. The skills report lists skills by name.
