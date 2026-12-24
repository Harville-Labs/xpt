# foreman

Reads a plan for a building job and works out who does what, and when.

```
start 2026-04-27
holiday 2026-04-28
crew Ada: mason, tiler
crew Bo: mason

job footing
  takes 1d
  skill mason
job walls
  takes 2.5h
  skill mason
  needs footing
```

`docs/planning.md` says how a plan is read and how the work is given out. The
same plan always gives the same result, on every run and on every machine.

The tests that have no expected value yet are new. Fill them in once the output
is right.
