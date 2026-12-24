from dataclasses import dataclass
from datetime import date

from invoicer.discounts import coupon_discounts, volume_discount
from invoicer.orders import Order
from invoicer.shipping import goods_value, shipping_cents
from invoicer.tax import SHIPPING, tax_cents


@dataclass(frozen=True)
class InvoiceLine:
    sku: str
    quantity: int
    gross: int
    volume_discount: int
    coupon_discount: int
    net: int
    tax: int


@dataclass(frozen=True)
class Invoice:
    number: str
    customer: str
    country: str
    issued: date
    lines: tuple[InvoiceLine, ...]
    shipping: int
    shipping_tax: int

    @property
    def net(self) -> int:
        return sum(line.net for line in self.lines) + self.shipping

    @property
    def tax(self) -> int:
        return sum(line.tax for line in self.lines) + self.shipping_tax

    @property
    def total(self) -> int:
        return self.net + self.tax


def invoice_number(order: Order) -> str:
    return f"INV-{order.placed.year}-{order.number:05d}"


def make_invoice(order: Order) -> Invoice:
    after_volume = [
        line.item.unit_cents * line.quantity - volume_discount(line) for line in order.lines
    ]
    nets = after_volume
    for i, coupon in enumerate(coupon_discounts(order.coupon, order.lines, after_volume)):
        nets[i] -= coupon
    lines = []
    for line, net in zip(order.lines, nets, strict=True):
        gross = line.item.unit_cents * line.quantity
        volume = volume_discount(line)
        lines.append(InvoiceLine(
            sku=line.item.sku,
            quantity=line.quantity,
            gross=gross,
            volume_discount=volume,
            coupon_discount=gross - volume - net,
            net=net,
            tax=tax_cents(net, order.country, line.item.category),
        ))
    goods = goods_value(order.lines, after_volume)
    shipping = shipping_cents(order.lines, order.country, goods)
    return Invoice(
        number=invoice_number(order),
        customer=order.customer,
        country=order.country,
        issued=order.placed,
        lines=tuple(lines),
        shipping=shipping,
        shipping_tax=tax_cents(shipping, order.country, SHIPPING),
    )


def invoice_summary(invoice: Invoice) -> dict:
    return {
        "number": invoice.number,
        "lines": [
            {
                "sku": line.sku,
                "quantity": line.quantity,
                "gross": line.gross,
                "discount": line.volume_discount + line.coupon_discount,
                "net": line.net,
                "tax": line.tax,
            }
            for line in invoice.lines
        ],
        "shipping": invoice.shipping,
        "shipping_tax": invoice.shipping_tax,
        "net": invoice.net,
        "tax": invoice.tax,
        "total": invoice.total,
    }
