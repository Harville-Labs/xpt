from datetime import date

from invoicer.invoice import Invoice, make_invoice
from invoicer.orders import parse_order


def order(
    *lines: tuple[str, int],
    number: int = 12,
    country: str = "NL",
    placed: str = "2026-03-14",
    customer: str = "Okafor",
    coupon: dict | None = None,
) -> Invoice:
    return make_invoice(parse_order({
        "number": number,
        "customer": customer,
        "country": country,
        "placed": placed,
        "lines": [{"sku": sku, "quantity": quantity} for sku, quantity in lines],
        "coupon": coupon,
    }))


def day(text: str) -> date:
    return date.fromisoformat(text)
