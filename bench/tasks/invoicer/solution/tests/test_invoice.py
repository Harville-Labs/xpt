from invoicer.invoice import invoice_summary
from shop import order
from xpt import expect


def test_a_single_mug():
    expect(
        invoice_summary(order(("KT-MUG", 1))),
        {
            "number": "INV-2026-00012",
            "lines": [{
                "sku": "KT-MUG",
                "quantity": 1,
                "gross": 1250,
                "discount": 0,
                "net": 1250,
                "tax": 263,
            }],
            "shipping": 395,
            "shipping_tax": 83,
            "net": 1645,
            "tax": 346,
            "total": 1991,
        },
    )


def test_repeated_skus_become_one_line():
    expect(
        invoice_summary(order(("KT-MUG", 1), ("TE-GREEN", 2), ("KT-MUG", 2))),
        {
            "number": "INV-2026-00012",
            "lines": [
                {
                    "sku": "KT-MUG",
                    "quantity": 3,
                    "gross": 3750,
                    "discount": 0,
                    "net": 3750,
                    "tax": 788,
                },
                {
                    "sku": "TE-GREEN",
                    "quantity": 2,
                    "gross": 1298,
                    "discount": 0,
                    "net": 1298,
                    "tax": 117,
                },
            ],
            "shipping": 595,
            "shipping_tax": 125,
            "net": 5643,
            "tax": 1030,
            "total": 6673,
        },
    )


def test_a_box_of_books():
    expect(
        invoice_summary(order(("BK-NOVEL", 3), ("BK-ATLAS", 1), number=31)),
        {
            "number": "INV-2026-00031",
            "lines": [
                {
                    "sku": "BK-NOVEL",
                    "quantity": 3,
                    "gross": 2985,
                    "discount": 0,
                    "net": 2985,
                    "tax": 269,
                },
                {
                    "sku": "BK-ATLAS",
                    "quantity": 1,
                    "gross": 1899,
                    "discount": 0,
                    "net": 1899,
                    "tax": 171,
                },
            ],
            "shipping": 595,
            "shipping_tax": 125,
            "net": 5479,
            "tax": 565,
            "total": 6044,
        },
    )


def test_tea_sent_to_france():
    expect(
        invoice_summary(order(("TE-GREEN", 4), ("KT-MUG", 1), number=32, country="FR")),
        {
            "number": "INV-2026-00032",
            "lines": [
                {
                    "sku": "TE-GREEN",
                    "quantity": 4,
                    "gross": 2596,
                    "discount": 0,
                    "net": 2596,
                    "tax": 143,
                },
                {
                    "sku": "KT-MUG",
                    "quantity": 1,
                    "gross": 1250,
                    "discount": 0,
                    "net": 1250,
                    "tax": 250,
                },
            ],
            "shipping": 1195,
            "shipping_tax": 239,
            "net": 5041,
            "tax": 632,
            "total": 5673,
        },
    )


def test_ten_hinges_get_the_first_volume_discount():
    expect(
        invoice_summary(order(("HW-HINGE", 10), number=40)),
        {
            "number": "INV-2026-00040",
            "lines": [{
                "sku": "HW-HINGE",
                "quantity": 10,
                "gross": 3450,
                "discount": 173,
                "net": 3277,
                "tax": 688,
            }],
            "shipping": 595,
            "shipping_tax": 125,
            "net": 3872,
            "tax": 813,
            "total": 4685,
        },
    )


def test_sixty_hinges_get_the_second_volume_discount():
    expect(
        invoice_summary(order(("HW-HINGE", 60), number=41)),
        {
            "number": "INV-2026-00041",
            "lines": [{
                "sku": "HW-HINGE",
                "quantity": 60,
                "gross": 20700,
                "discount": 2070,
                "net": 18630,
                "tax": 3912,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 18630,
            "tax": 3912,
            "total": 22542,
        },
    )


def test_fifty_hinges():
    expect(
        invoice_summary(order(("HW-HINGE", 50), number=47)),
        {
            "number": "INV-2026-00047",
            "lines": [{
                "sku": "HW-HINGE",
                "quantity": 50,
                "gross": 17250,
                "discount": 1725,
                "net": 15525,
                "tax": 3260,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 15525,
            "tax": 3260,
            "total": 18785,
        },
    )


def test_a_novel_sent_to_germany():
    expect(
        invoice_summary(order(("BK-NOVEL", 1), number=48, country="DE")),
        {
            "number": "INV-2026-00048",
            "lines": [{
                "sku": "BK-NOVEL",
                "quantity": 1,
                "gross": 995,
                "discount": 0,
                "net": 995,
                "tax": 70,
            }],
            "shipping": 995,
            "shipping_tax": 189,
            "net": 1990,
            "tax": 259,
            "total": 2249,
        },
    )


def test_two_hundred_screws():
    expect(
        invoice_summary(order(("HW-SCREW", 200), number=42)),
        {
            "number": "INV-2026-00042",
            "lines": [{
                "sku": "HW-SCREW",
                "quantity": 200,
                "gross": 1400,
                "discount": 140,
                "net": 1260,
                "tax": 265,
            }],
            "shipping": 595,
            "shipping_tax": 125,
            "net": 1855,
            "tax": 390,
            "total": 2245,
        },
    )


def test_two_pans_ship_for_free():
    expect(
        invoice_summary(order(("KT-PAN", 2), number=43)),
        {
            "number": "INV-2026-00043",
            "lines": [{
                "sku": "KT-PAN",
                "quantity": 2,
                "gross": 10980,
                "discount": 0,
                "net": 10980,
                "tax": 2306,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 10980,
            "tax": 2306,
            "total": 13286,
        },
    )


def test_three_pans_to_germany():
    expect(
        invoice_summary(order(("KT-PAN", 3), number=44, country="DE")),
        {
            "number": "INV-2026-00044",
            "lines": [{
                "sku": "KT-PAN",
                "quantity": 3,
                "gross": 16470,
                "discount": 0,
                "net": 16470,
                "tax": 3129,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 16470,
            "tax": 3129,
            "total": 19599,
        },
    )


def test_gift_cards_have_no_tax_and_no_shipping():
    expect(
        invoice_summary(order(("GC-25", 12), number=45)),
        {
            "number": "INV-2026-00045",
            "lines": [{
                "sku": "GC-25",
                "quantity": 12,
                "gross": 30000,
                "discount": 0,
                "net": 30000,
                "tax": 0,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 30000,
            "tax": 0,
            "total": 30000,
        },
    )


def test_gift_cards_do_not_pay_for_shipping():
    expect(
        invoice_summary(order(("GC-25", 6), ("KT-MUG", 2), number=46)),
        {
            "number": "INV-2026-00046",
            "lines": [
                {
                    "sku": "GC-25",
                    "quantity": 6,
                    "gross": 15000,
                    "discount": 0,
                    "net": 15000,
                    "tax": 0,
                },
                {
                    "sku": "KT-MUG",
                    "quantity": 2,
                    "gross": 2500,
                    "discount": 0,
                    "net": 2500,
                    "tax": 525,
                },
            ],
            "shipping": 595,
            "shipping_tax": 125,
            "net": 18095,
            "tax": 650,
            "total": 18745,
        },
    )
