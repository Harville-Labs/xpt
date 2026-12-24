from decimal import Decimal

from invoicer.catalog import GIFT_CARD
from invoicer.money import percent_of

STANDARD = "standard"
SHIPPING = "shipping"
RATES = {
    "NL": {STANDARD: Decimal(21), "book": Decimal(9), "food": Decimal(9)},
    "DE": {STANDARD: Decimal(19), "book": Decimal(7), "food": Decimal(7), SHIPPING: Decimal(7)},
    "FR": {STANDARD: Decimal(20), "book": Decimal("5.5"), "food": Decimal("5.5")},
}


class UnknownCountry(Exception):
    def __init__(self, country: str):
        super().__init__(f"No tax rates for {country!r}. Known: {', '.join(RATES)}.")


def rate_for(country: str, category: str) -> Decimal:
    if country not in RATES:
        raise UnknownCountry(country)
    if category == GIFT_CARD:
        return Decimal(0)
    rates = RATES[country]
    return rates.get(category, rates[STANDARD])


def tax_cents(cents: int, country: str, category: str) -> int:
    return percent_of(cents, rate_for(country, category))
