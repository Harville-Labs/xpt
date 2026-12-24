from invoicer.catalog import GIFT_CARD
from invoicer.orders import OrderLine

FREE_FROM_CENTS = 10000
HOME = "NL"
BANDS = ((500, 395), (2000, 595), (10000, 895))
HEAVY_CENTS = 1495
ABROAD_CENTS = 600


def total_grams(lines: tuple[OrderLine, ...]) -> int:
    return sum(line.item.grams * line.quantity for line in lines)


def goods_value(lines: tuple[OrderLine, ...], amounts: list[int]) -> int:
    return sum(
        amount
        for line, amount in zip(lines, amounts, strict=True)
        if line.item.category != GIFT_CARD
    )


def shipping_cents(lines: tuple[OrderLine, ...], country: str, goods: int) -> int:
    grams = total_grams(lines)
    if grams == 0 or goods >= FREE_FROM_CENTS:
        return 0
    base = next((cents for limit, cents in BANDS if grams <= limit), HEAVY_CENTS)
    return base if country == HOME else base + ABROAD_CENTS
