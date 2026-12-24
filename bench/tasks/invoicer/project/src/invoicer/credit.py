from dataclasses import dataclass
from datetime import date

from invoicer.invoice import Invoice
from invoicer.money import share_of


@dataclass(frozen=True)
class CreditLine:
    sku: str
    quantity: int
    net: int
    tax: int


@dataclass(frozen=True)
class CreditNote:
    number: str
    invoice: str
    customer: str
    issued: date
    lines: tuple[CreditLine, ...]
    shipping: int
    shipping_tax: int

    @property
    def total(self) -> int:
        lines = sum(line.net + line.tax for line in self.lines)
        return lines + self.shipping + self.shipping_tax


class BadReturn(Exception):
    pass


def _notes_for(invoice: Invoice, notes: list[CreditNote]) -> list[CreditNote]:
    return [note for note in notes if note.customer == invoice.customer]


def _credited(earlier: list[CreditNote], sku: str) -> tuple[int, int, int]:
    lines = [line for note in earlier for line in note.lines if line.sku == sku]
    return (
        sum(line.quantity for line in lines),
        sum(line.net for line in lines),
        sum(line.tax for line in lines),
    )


def credit_note(
    invoice: Invoice, returned: dict[str, int], issued: date, notes: list[CreditNote]
) -> CreditNote:
    earlier = _notes_for(invoice, notes)
    unknown = sorted(set(returned) - {line.sku for line in invoice.lines})
    if unknown:
        raise BadReturn(f"{invoice.number} has no line for {', '.join(unknown)}.")
    lines = []
    complete = True
    for line in invoice.lines:
        quantity = returned.get(line.sku, 0)
        before, net_before, tax_before = _credited(earlier, line.sku)
        open_units = line.quantity - before
        if quantity > open_units:
            raise BadReturn(f"{line.sku}: {quantity} returned, but only {open_units} are left.")
        complete = complete and quantity == open_units
        if quantity == 0:
            continue
        if quantity == open_units:
            net, tax = -line.net - net_before, -line.tax - tax_before
        else:
            net = share_of(-line.net, quantity, line.quantity)
            tax = share_of(-line.tax, quantity, line.quantity)
        lines.append(CreditLine(line.sku, quantity, net, tax))
    return CreditNote(
        number=f"{invoice.number}-C{len(earlier) + 1}",
        invoice=invoice.number,
        customer=invoice.customer,
        issued=issued,
        lines=tuple(lines),
        shipping=-invoice.shipping if complete else 0,
        shipping_tax=-invoice.shipping_tax if complete else 0,
    )


def credit_summary(note: CreditNote) -> dict:
    return {
        "number": note.number,
        "lines": [
            {"sku": line.sku, "quantity": line.quantity, "net": line.net, "tax": line.tax}
            for line in note.lines
        ],
        "shipping": note.shipping,
        "shipping_tax": note.shipping_tax,
        "total": note.total,
    }
