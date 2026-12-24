from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoicer.catalog import Item, find_item


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: Decimal | None = None
    cents: int | None = None


@dataclass(frozen=True)
class OrderLine:
    item: Item
    quantity: int


@dataclass(frozen=True)
class Order:
    number: int
    customer: str
    country: str
    placed: date
    lines: tuple[OrderLine, ...]
    coupon: Coupon | None = None


class BadOrder(Exception):
    pass


def parse_coupon(data: dict | None) -> Coupon | None:
    if data is None:
        return None
    if ("percent" in data) == ("cents" in data):
        raise BadOrder(f"Coupon {data.get('code')!r} needs either percent or cents.")
    if "percent" in data:
        return Coupon(data["code"], percent=Decimal(str(data["percent"])))
    return Coupon(data["code"], cents=int(data["cents"]))


def parse_order(data: dict) -> Order:
    quantities: dict[str, int] = {}
    for line in data["lines"]:
        if line["quantity"] <= 0:
            raise BadOrder(f"{line['sku']} has quantity {line['quantity']}. Use 1 or more.")
        quantities[line["sku"]] = quantities.get(line["sku"], 0) + line["quantity"]
    if not quantities:
        raise BadOrder(f"Order {data['number']} has no lines.")
    return Order(
        number=data["number"],
        customer=data["customer"],
        country=data["country"],
        placed=date.fromisoformat(data["placed"]),
        lines=tuple(OrderLine(find_item(sku), n) for sku, n in quantities.items()),
        coupon=parse_coupon(data.get("coupon")),
    )
