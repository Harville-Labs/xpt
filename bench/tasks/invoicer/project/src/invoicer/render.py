from invoicer.credit import CreditNote
from invoicer.invoice import Invoice


def amount(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100:,}.{abs(cents) % 100:02d} EUR"


def render_invoice(invoice: Invoice) -> str:
    rows = [
        (f"{line.quantity} x {line.sku}", amount(line.net), amount(line.tax))
        for line in invoice.lines
    ]
    if invoice.shipping:
        rows.append(("Shipping", amount(invoice.shipping), amount(invoice.shipping_tax)))
    rows.append(("Total", amount(invoice.net), amount(invoice.tax)))
    text = [f"{invoice.number}  {invoice.customer}  {invoice.issued.isoformat()}"]
    text += [f"{name:<18}{net:>14}{tax:>14}" for name, net, tax in rows]
    text.append(f"To pay: {amount(invoice.total)}")
    return "\n".join(text)


def render_credit_note(note: CreditNote) -> str:
    text = [f"{note.number}  {note.customer}  {note.issued.isoformat()}"]
    text += [f"{line.quantity} x {line.sku}: {amount(line.net + line.tax)}" for line in note.lines]
    if note.shipping:
        text.append(f"Shipping: {amount(note.shipping + note.shipping_tax)}")
    text.append(f"To receive: {amount(-note.total)}")
    return "\n".join(text)
