from foreman.plan import Plan, read_plan

SHED = """
start 2026-04-06
crew Ada: mason, tiler
crew Bo: mason, carpenter
crew Cy: painter

job footing
  takes 1d
  skill mason
job walls
  takes 1d
  skill mason
  needs footing
job roof
  takes 1h30m
  skill carpenter
  needs walls
job floor
  takes 4.1h
  skill tiler
  needs walls
job paint
  takes 3h
  skill painter
  needs roof, floor
"""

KITCHEN = """
start 2026-04-09
set hours.close 16:00
set buffer.painter 12h
crew Dee: plumber, tiler
crew Eli: electrician, painter
crew Fay: painter, tiler

job strip
  takes 5h
  skill tiler
job pipes
  takes 6h
  skill plumber
  needs strip
job wiring
  takes 6h
  skill electrician
  needs strip
job ceiling
  takes 2h
  skill painter
  needs wiring
job backsplash
  takes 4h
  skill tiler
  needs pipes, ceiling
"""

FENCE = """
start 2026-04-10
crew Gus: carpenter
crew Hal: carpenter

job north
  takes 4h
  skill carpenter
job east
  takes 4h
  skill carpenter
job south
  takes 4h
  skill carpenter
job west
  takes 4h
  skill carpenter
job gate
  takes 1.1h
  skill carpenter
  needs north, east, south, west
"""

PORCH = """
start 2026-04-16
set buffer.painter 24h
crew Ivy: joiner
crew Jon: joiner
crew Kim: painter

job frame
  takes 4h
  skill joiner
job steps
  takes 1d
  skill joiner
job beams
  takes 5h
  skill joiner
  needs frame
job trim
  takes 2h
  skill joiner
  needs steps
job primer
  takes 3h
  skill painter
  needs beams, trim
job rails
  takes 2h
  skill joiner
  needs primer
job gate
  takes 2h
  skill joiner
  needs primer
job lamp
  takes 0.375h
  skill joiner
  needs primer
"""


def plan(text: str, *extra: str) -> Plan:
    head, _, jobs = text.partition("crew")
    return read_plan(head + "".join(f"{line}\n" for line in extra) + "crew" + jobs)
