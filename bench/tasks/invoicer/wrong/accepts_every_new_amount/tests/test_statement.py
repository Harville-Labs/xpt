from invoicer.credit import credit_note
from invoicer.statement import Payment, statement
from shop import day, order
from xpt import expect

MARCH = order(("KT-MUG", 2), ("BK-NOVEL", 2), number=80, placed="2026-03-05")
LATE_MARCH = order(("KT-PAN", 2), number=81, placed="2026-03-28")
APRIL = order(("TE-GREEN", 3), number=90, placed="2026-04-11")
OTHER = order(("KT-MUG", 1), number=91, placed="2026-04-12", customer="Lindqvist")
RETURNED = credit_note(LATE_MARCH, {"KT-PAN": 1}, day("2026-04-03"), [])
PAID = Payment("Okafor", day("2026-03-30"), 5000)
INVOICES = [APRIL, MARCH, OTHER, LATE_MARCH]


def test_a_month_with_two_invoices_and_a_payment():
    expect(
        statement("Okafor", "2026-03", INVOICES, [], [PAID]),
        {
            "customer": "Okafor",
            "month": "2026-03",
            "opening": 0,
            "entries": [
                {"day": "2026-03-05", "what": "INV-2026-00080", "cents": 5914},
                {"day": "2026-03-28", "what": "INV-2026-00081", "cents": 13286},
                {"day": "2026-03-30", "what": "payment", "cents": -5000},
            ],
            "closing": 14200,
        },
    )


def test_the_next_month_opens_with_what_is_left():
    expect(
        statement("Okafor", "2026-04", INVOICES, [], [PAID]),
        {
            "customer": "Okafor",
            "month": "2026-04",
            "opening": 14200,
            "entries": [{"day": "2026-04-11", "what": "INV-2026-00090", "cents": 2553}],
            "closing": 16753,
        },
    )


def test_a_pan_from_march_comes_back_in_april():
    expect(
        statement("Okafor", "2026-04", INVOICES, [RETURNED], [PAID]),
        {
            "customer": "Okafor",
            "month": "2026-04",
            "opening": 14200,
            "entries": [
                {"day": "2026-04-03", "what": "INV-2026-00081-C1", "cents": -6643},
                {"day": "2026-04-11", "what": "INV-2026-00090", "cents": 2553},
            ],
            "closing": 10110,
        },
    )


def test_another_customer():
    expect(
        statement("Lindqvist", "2026-04", INVOICES, [RETURNED], [PAID]),
        {
            "customer": "Lindqvist",
            "month": "2026-04",
            "opening": 0,
            "entries": [{"day": "2026-04-12", "what": "INV-2026-00091", "cents": 1991}],
            "closing": 1991,
        },
    )


def test_a_month_without_entries():
    expect(
        statement("Lindqvist", "2026-03", INVOICES, [], [PAID]),
        {"customer": "Lindqvist", "month": "2026-03", "opening": 0, "entries": [], "closing": 0},
    )
