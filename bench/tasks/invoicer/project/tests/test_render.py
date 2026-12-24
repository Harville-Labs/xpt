from shop import day, order
from xpt import expect

from invoicer.credit import credit_note
from invoicer.render import amount, render_credit_note, render_invoice


def test_amounts():
    expect(
        [amount(cents) for cents in (0, 5, 123450, -99, -100000)],
        ["EUR 0.00", "EUR 0.05", "EUR 1,234.50", "EUR -0.99", "EUR -1,000.00"],
    )


def test_an_invoice_with_shipping():
    expect(
        render_invoice(order(("BK-NOVEL", 2), ("KT-MUG", 1), number=100)),
        """INV-00100  Okafor  2026-03-14
2 x BK-NOVEL           EUR 19.90      EUR 1.79
1 x KT-MUG             EUR 12.50      EUR 2.63
Shipping                EUR 5.95      EUR 0.00
Total                  EUR 38.35      EUR 4.42
To pay: EUR 42.77""",
    )


def test_an_invoice_without_shipping():
    expect(
        render_invoice(order(("KT-PAN", 4), ("GC-25", 1), number=101)),
        """INV-00101  Okafor  2026-03-14
4 x KT-PAN            EUR 219.60     EUR 46.12
1 x GC-25              EUR 25.00      EUR 0.00
Total                 EUR 244.60     EUR 46.12
To pay: EUR 290.72""",
    )


def test_a_credit_note():
    invoice = order(("BK-NOVEL", 2), number=102)
    note = credit_note(invoice, {"BK-NOVEL": 2}, day("2026-03-21"), [])
    expect(
        render_credit_note(note),
        """INV-00102-C1  Okafor  2026-03-21
2 x BK-NOVEL: EUR -21.69
Shipping: EUR -3.95
To receive: EUR 25.64""",
    )
