import pytest
from invoicer.credit import BadReturn, credit_note, credit_summary
from shop import day, order
from xpt import expect

MARCH_20 = day("2026-03-20")
APRIL_2 = day("2026-04-02")


def test_one_of_two_novels_comes_back():
    invoice = order(("BK-NOVEL", 2), ("KT-MUG", 1), number=70)
    expect(
        credit_summary(credit_note(invoice, {"BK-NOVEL": 1}, MARCH_20, [])),
        {
            "number": "INV-2026-00070-C1",
            "lines": [{"sku": "BK-NOVEL", "quantity": 1, "net": -995, "tax": -90}],
            "shipping": 0,
            "shipping_tax": 0,
            "total": -1085,
        },
    )


def test_half_a_discounted_line_comes_back():
    invoice = order(("HW-HINGE", 10), ("KT-MUG", 1), number=71)
    expect(
        credit_summary(credit_note(invoice, {"HW-HINGE": 5}, MARCH_20, [])),
        {
            "number": "INV-2026-00071-C1",
            "lines": [{"sku": "HW-HINGE", "quantity": 5, "net": -1640, "tax": -345}],
            "shipping": 0,
            "shipping_tax": 0,
            "total": -1985,
        },
    )


def test_a_whole_order_comes_back_at_once():
    invoice = order(("BK-ATLAS", 1), ("TE-GREEN", 1), number=72)
    expect(
        credit_summary(credit_note(invoice, {"BK-ATLAS": 1, "TE-GREEN": 1}, MARCH_20, [])),
        {
            "number": "INV-2026-00072-C1",
            "lines": [
                {"sku": "BK-ATLAS", "quantity": 1, "net": -1899, "tax": -171},
                {"sku": "TE-GREEN", "quantity": 1, "net": -649, "tax": -58},
            ],
            "shipping": -595,
            "shipping_tax": -125,
            "total": -3497,
        },
    )


def test_a_whole_order_comes_back_in_two_parcels():
    invoice = order(("KT-MUG", 3), number=73)
    first = credit_note(invoice, {"KT-MUG": 1}, MARCH_20, [])
    second = credit_note(invoice, {"KT-MUG": 2}, APRIL_2, [first])
    expect(
        [credit_summary(first), credit_summary(second)],
        [
            {
                "number": "INV-2026-00073-C1",
                "lines": [{"sku": "KT-MUG", "quantity": 1, "net": -1250, "tax": -263}],
                "shipping": 0,
                "shipping_tax": 0,
                "total": -1513,
            },
            {
                "number": "INV-2026-00073-C2",
                "lines": [{"sku": "KT-MUG", "quantity": 2, "net": -2500, "tax": -525}],
                "shipping": -595,
                "shipping_tax": -125,
                "total": -3745,
            },
        ],
    )


def test_part_of_a_line_with_a_coupon_comes_back():
    invoice = order(
        ("HW-HINGE", 6), ("TE-GREEN", 2), number=74, coupon={"code": "SORRY", "cents": 425}
    )
    expect(
        credit_summary(credit_note(invoice, {"HW-HINGE": 1, "TE-GREEN": 1}, MARCH_20, [])),
        {
            "number": "INV-2026-00074-C1",
            "lines": [
                {"sku": "HW-HINGE", "quantity": 1, "net": -302, "tax": -63},
                {"sku": "TE-GREEN", "quantity": 1, "net": -567, "tax": -51},
            ],
            "shipping": 0,
            "shipping_tax": 0,
            "total": -983,
        },
    )


def test_most_of_a_line_comes_back():
    invoice = order(("KT-MUG", 6), number=76, coupon={"code": "SORRY", "cents": 531})
    expect(
        credit_summary(credit_note(invoice, {"KT-MUG": 5}, MARCH_20, [])),
        {
            "number": "INV-2026-00076-C1",
            "lines": [{"sku": "KT-MUG", "quantity": 5, "net": -5810, "tax": -1220}],
            "shipping": 0,
            "shipping_tax": 0,
            "total": -7030,
        },
    )


def test_the_same_goods_come_back_from_two_orders():
    invoice = order(("KT-MUG", 2), number=77)
    other = order(("KT-MUG", 3), number=78)
    first = credit_note(other, {"KT-MUG": 1}, MARCH_20, [])
    expect(
        credit_summary(credit_note(invoice, {"KT-MUG": 1}, APRIL_2, [first])),
        {
            "number": "INV-2026-00077-C1",
            "lines": [{"sku": "KT-MUG", "quantity": 1, "net": -1250, "tax": -263}],
            "shipping": 0,
            "shipping_tax": 0,
            "total": -1513,
        },
    )


def test_more_units_than_were_sold():
    invoice = order(("KT-MUG", 2), number=75)
    first = credit_note(invoice, {"KT-MUG": 1}, MARCH_20, [])
    with pytest.raises(BadReturn, match="only 1 are left"):
        credit_note(invoice, {"KT-MUG": 2}, APRIL_2, [first])


def test_an_item_that_was_not_sold():
    with pytest.raises(BadReturn, match="no line for KT-PAN"):
        credit_note(order(("KT-MUG", 1)), {"KT-PAN": 1}, MARCH_20, [])
