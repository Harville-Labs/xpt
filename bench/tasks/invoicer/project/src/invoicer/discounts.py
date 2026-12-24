from bisect import bisect_left
from decimal import Decimal

from invoicer.catalog import GIFT_CARD
from invoicer.money import percent_of, spread
from invoicer.orders import Coupon, OrderLine

VOLUME_STARTS = (10, 50)
VOLUME_PERCENTS = (Decimal(0), Decimal(5), Decimal(10))


def volume_discount(line: OrderLine) -> int:
    if line.item.category == GIFT_CARD:
        return 0
    gross = line.item.unit_cents * line.quantity
    return gross - percent_of(
        gross, 100 - VOLUME_PERCENTS[bisect_left(VOLUME_STARTS, line.quantity)]
    )


def coupon_discounts(
    coupon: Coupon | None, lines: tuple[OrderLine, ...], amounts: list[int]
) -> list[int]:
    if coupon is None:
        return [0 for _ in amounts]
    eligible = [
        0 if line.item.category == GIFT_CARD else amount
        for line, amount in zip(lines, amounts, strict=True)
    ]
    if coupon.percent is not None:
        return [percent_of(amount, coupon.percent) for amount in eligible]
    return spread(min(coupon.cents or 0, sum(eligible)), eligible)
