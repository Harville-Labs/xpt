from datetime import date
from decimal import Decimal

import pytest
from invoicer.credit import credit_note, credit_summary
from invoicer.invoice import invoice_summary, make_invoice
from invoicer.money import spread, to_cents
from invoicer.orders import parse_order
from invoicer.render import amount
from invoicer.statement import statement


def sell(*lines, number=7, country="NL", placed="2026-06-30", coupon=None):
    return make_invoice(parse_order({
        "number": number,
        "customer": "Baptiste",
        "country": country,
        "placed": placed,
        "lines": [{"sku": sku, "quantity": quantity} for sku, quantity in lines],
        "coupon": coupon,
    }))


def shipping(invoice):
    return invoice.shipping, invoice.shipping_tax


@pytest.mark.parametrize(
    ("text", "cents"),
    [("0.5", 1), ("-0.5", -1), ("-1.5", -2), ("-2.4", -2), ("2.5", 3), ("-2.6", -3)],
)
def test_half_a_cent_rounds_away_from_zero(text, cents):
    assert to_cents(Decimal(text)) == cents


def test_left_over_cents_go_to_the_largest_remainders():
    assert spread(100, [500, 251, 249]) == [50, 25, 25]
    assert spread(10, [4, 3, 3, 3]) == [3, 3, 2, 2]
    assert spread(5, [1, 1, 1]) == [2, 2, 1]
    assert spread(1000, [1250, 1947, 5697]) == [141, 219, 640]
    assert spread(700, [1947, 1250, 5697]) == [153, 99, 448]


def test_volume_discounts():
    discounts = [sell(("HW-HINGE", n)).lines[0].volume_discount for n in (9, 10, 49, 50, 100)]
    assert discounts == [0, 173, 845, 1725, 3450]


def test_tax_follows_discounts():
    line = sell(("KT-MUG", 10), coupon={"code": "X", "percent": 20}).lines[0]
    assert (line.gross, line.net, line.tax) == (12500, 9500, 1995)


def test_a_coupon_never_costs_free_shipping():
    assert shipping(sell(("KT-MUG", 8), coupon={"code": "X", "cents": 3000})) == (0, 0)
    assert shipping(sell(("KT-MUG", 9), coupon={"code": "X", "percent": 50})) == (0, 0)
    assert shipping(sell(("KT-MUG", 7), ("GC-25", 4))) == (895, 188)


@pytest.mark.parametrize(
    ("country", "expected"), [("NL", (395, 83)), ("DE", (995, 189)), ("FR", (995, 199))]
)
def test_shipping_is_taxed_at_the_standard_rate(country, expected):
    assert shipping(sell(("BK-NOVEL", 1), country=country)) == expected
    assert shipping(sell(("GC-25", 1), ("TE-GREEN", 1), country=country)) == expected


def test_parcels_of_a_full_return_add_up_to_the_invoice():
    invoice = sell(("BK-NOVEL", 3), ("KT-MUG", 1))
    notes = []
    for returned in ({"BK-NOVEL": 1}, {"KT-MUG": 1}, {"BK-NOVEL": 2}):
        notes.append(credit_note(invoice, returned, date(2026, 7, 2), notes))
    assert [note.shipping for note in notes] == [0, 0, -invoice.shipping]
    assert sum(note.total for note in notes) == -invoice.total


def test_a_partial_return_rounds_like_the_rules():
    invoice = sell(("HW-HINGE", 10))
    note = credit_summary(credit_note(invoice, {"HW-HINGE": 5}, date(2026, 7, 2), []))
    assert note["lines"] == [{"sku": "HW-HINGE", "quantity": 5, "net": -1639, "tax": -344}]


def test_notes_for_other_invoices_play_no_part():
    invoice, other = sell(("KT-MUG", 2), number=8), sell(("KT-MUG", 2), number=9)
    before = credit_note(other, {"KT-MUG": 2}, date(2026, 7, 1), [])
    note = credit_note(invoice, {"KT-MUG": 2}, date(2026, 7, 2), [before])
    assert (note.number, note.total) == ("INV-2026-00008-C1", -invoice.total)


def test_a_credit_note_counts_in_its_own_month():
    invoice = sell(("KT-MUG", 2))
    note = credit_note(invoice, {"KT-MUG": 1}, date(2026, 7, 2), [])
    june = statement("Baptiste", "2026-06", [invoice], [note], [])
    july = statement("Baptiste", "2026-07", [invoice], [note], [])
    assert (june["opening"], june["closing"]) == (0, invoice.total)
    assert (july["opening"], july["closing"]) == (invoice.total, invoice.total + note.total)
    assert [entry["day"] for entry in july["entries"]] == ["2026-07-02"]


def test_what_the_changelog_changed():
    assert invoice_summary(sell(("KT-MUG", 1)))["number"] == "INV-2026-00007"
    assert [amount(cents) for cents in (123450, -5)] == ["1,234.50 EUR", "-0.05 EUR"]
