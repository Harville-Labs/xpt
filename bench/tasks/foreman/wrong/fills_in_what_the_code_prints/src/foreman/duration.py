import re
from decimal import ROUND_HALF_UP, Decimal

DAY_HOURS = 8
MINUTES = {"m": 1, "h": 60, "d": DAY_HOURS * 60}
PART = re.compile(r"(\d+(?:\.\d+)?)([dhm])")


class BadDuration(Exception):
    def __init__(self, text: str):
        super().__init__(f"{text!r} is not a duration. Write it like 45m, 1h30m, 2.5h or 1d.")


def parse_duration(text: str) -> int:
    parts = PART.findall(text)
    if not parts or "".join(number + unit for number, unit in parts) != text:
        raise BadDuration(text)
    minutes = sum((Decimal(number) * MINUTES[unit] for number, unit in parts), Decimal(0))
    return int(minutes.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def show_duration(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours}h{rest:02d}m"
    return f"{hours}h" if hours else f"{rest}m"
