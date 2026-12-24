from invoicer.credit import credit_note
from invoicer.render import amount, render_credit_note, render_invoice
from shop import day, order
from xpt import expect


def test_amounts():
    expect(
        [amount(cents) for cents in (0, 5, 123450, -99, -100000)],
        ["0.00 EUR", "0.05 EUR", "1,234.50 EUR", "-0.99 EUR", "-1,000.00 EUR"],
    )


def test_an_invoice_with_shipping():
    expect(
        render_invoice(order(("BK-NOVEL", 2), ("KT-MUG", 1), number=100)),
        """INV-2026-00100  Okafor  2026-03-14
2 x BK-NOVEL           19.90 EUR      1.79 EUR
1 x KT-MUG             12.50 EUR      2.63 EUR
Shipping                5.95 EUR      1.25 EUR
Total                  38.35 EUR      5.67 EUR
To pay: 44.02 EUR""",
    )


def test_an_invoice_without_shipping():
    expect(
        render_invoice(order(("KT-PAN", 4), ("GC-25", 1), number=101)),
        """INV-2026-00101  Okafor  2026-03-14
4 x KT-PAN            219.60 EUR     46.12 EUR
1 x GC-25              25.00 EUR      0.00 EUR
Total                 244.60 EUR     46.12 EUR
To pay: 290.72 EUR""",
    )


def test_a_credit_note():
    invoice = order(("BK-NOVEL", 2), number=102)
    note = credit_note(invoice, {"BK-NOVEL": 2}, day("2026-03-21"), [])
    expect(
        render_credit_note(note),
        """INV-2026-00102-C1  Okafor  2026-03-21
2 x BK-NOVEL: -21.69 EUR
Shipping: -4.78 EUR
To receive: 26.47 EUR""",
    )
