from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal


def to_cents(amount: Decimal) -> int:
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(cents: int, percent: Decimal) -> int:
    return to_cents(Decimal(cents) * percent / 100)


def share_of(cents: int, part: int, whole: int) -> int:
    return to_cents(Decimal(cents) / whole) * part


def spread(total: int, weights: Sequence[int]) -> list[int]:
    whole = sum(weights)
    if whole == 0:
        return [0 for _ in weights]
    exact = [total * weight / whole for weight in weights]
    shares = [int(share) for share in exact]
    left = total - sum(shares)
    order = sorted(range(len(weights)), key=lambda i: shares[i] - exact[i])
    for i in order[:left]:
        shares[i] += 1
    return shares
