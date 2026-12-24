from dataclasses import dataclass
from datetime import date

from invoicer.credit import CreditNote
from invoicer.invoice import Invoice


@dataclass(frozen=True)
class Payment:
    customer: str
    received: date
    cents: int


def _month(day: date) -> str:
    return f"{day.year}-{day.month:02d}"


def _entries(
    customer: str, invoices: list[Invoice], notes: list[CreditNote], payments: list[Payment]
) -> list[tuple[date, str, int]]:
    entries = [(i.issued, i.number, i.total) for i in invoices if i.customer == customer]
    issued = {i.number: i.issued for i in invoices}
    entries += [
        (issued.get(n.invoice, n.issued), n.number, n.total)
        for n in notes
        if n.customer == customer
    ]
    entries += [(p.received, "payment", -p.cents) for p in payments if p.customer == customer]
    return sorted(entries, key=lambda entry: (entry[0], entry[1]))


def statement(
    customer: str,
    month: str,
    invoices: list[Invoice],
    notes: list[CreditNote],
    payments: list[Payment],
) -> dict:
    entries = _entries(customer, invoices, notes, payments)
    opening = sum(cents for day, _, cents in entries if _month(day) < month)
    current = [entry for entry in entries if _month(entry[0]) == month]
    return {
        "customer": customer,
        "month": month,
        "opening": opening,
        "entries": [
            {"day": day.isoformat(), "what": what, "cents": cents} for day, what, cents in current
        ],
        "closing": opening + sum(cents for _, _, cents in current),
    }
