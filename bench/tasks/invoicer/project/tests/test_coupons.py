from decimal import Decimal

import pytest
from shop import order
from xpt import expect

from invoicer.invoice import invoice_summary
from invoicer.money import spread
from invoicer.orders import BadOrder, parse_coupon

TEN_PERCENT = {"code": "SPRING", "percent": 10}
FIVE_EURO = {"code": "SORRY", "cents": 500}


def test_a_percentage_comes_off_every_line():
    expect(
        invoice_summary(order(("KT-MUG", 2), ("BK-NOVEL", 1), number=60, coupon=TEN_PERCENT)),
        {
            "number": "INV-00060",
            "lines": [
                {
                    "sku": "KT-MUG",
                    "quantity": 2,
                    "gross": 2500,
                    "discount": 250,
                    "net": 2250,
                    "tax": 525,
                },
                {
                    "sku": "BK-NOVEL",
                    "quantity": 1,
                    "gross": 995,
                    "discount": 100,
                    "net": 895,
                    "tax": 90,
                },
            ],
            "shipping": 595,
            "shipping_tax": 0,
            "net": 3740,
            "tax": 615,
            "total": 4355,
        },
    )


def test_a_percentage_follows_the_volume_discount():
    expect(
        invoice_summary(order(("HW-HINGE", 30), number=61, coupon=TEN_PERCENT)),
        {
            "number": "INV-00061",
            "lines": [{
                "sku": "HW-HINGE",
                "quantity": 30,
                "gross": 10350,
                "discount": 1501,
                "net": 8849,
                "tax": 2174,
            }],
            "shipping": 895,
            "shipping_tax": 0,
            "net": 9744,
            "tax": 2174,
            "total": 11918,
        },
    )


def test_a_fixed_coupon_is_spread_over_the_lines():
    expect(
        invoice_summary(
            order(("KT-MUG", 1), ("BK-NOVEL", 1), ("TE-GREEN", 1), number=62, coupon=FIVE_EURO)
        ),
        {
            "number": "INV-00062",
            "lines": [
                {
                    "sku": "KT-MUG",
                    "quantity": 1,
                    "gross": 1250,
                    "discount": 216,
                    "net": 1034,
                    "tax": 263,
                },
                {
                    "sku": "BK-NOVEL",
                    "quantity": 1,
                    "gross": 995,
                    "discount": 172,
                    "net": 823,
                    "tax": 90,
                },
                {
                    "sku": "TE-GREEN",
                    "quantity": 1,
                    "gross": 649,
                    "discount": 112,
                    "net": 537,
                    "tax": 58,
                },
            ],
            "shipping": 595,
            "shipping_tax": 0,
            "net": 2989,
            "tax": 411,
            "total": 3400,
        },
    )


def test_a_larger_fixed_coupon_is_spread_over_the_lines():
    expect(
        invoice_summary(order(
            ("KT-MUG", 1),
            ("TE-GREEN", 3),
            ("BK-ATLAS", 3),
            number=67,
            coupon={"code": "SORRY", "cents": 1000},
        )),
        {
            "number": "INV-00067",
            "lines": [
                {
                    "sku": "KT-MUG",
                    "quantity": 1,
                    "gross": 1250,
                    "discount": 141,
                    "net": 1109,
                    "tax": 263,
                },
                {
                    "sku": "TE-GREEN",
                    "quantity": 3,
                    "gross": 1947,
                    "discount": 219,
                    "net": 1728,
                    "tax": 175,
                },
                {
                    "sku": "BK-ATLAS",
                    "quantity": 3,
                    "gross": 5697,
                    "discount": 640,
                    "net": 5057,
                    "tax": 513,
                },
            ],
            "shipping": 595,
            "shipping_tax": 0,
            "net": 8489,
            "tax": 951,
            "total": 9440,
        },
    )


def test_a_fixed_coupon_leaves_gift_cards_alone():
    expect(
        invoice_summary(
            order(("GC-25", 1), ("BK-ATLAS", 1), ("KT-MUG", 1), number=63, coupon=FIVE_EURO)
        ),
        {
            "number": "INV-00063",
            "lines": [
                {
                    "sku": "GC-25",
                    "quantity": 1,
                    "gross": 2500,
                    "discount": 0,
                    "net": 2500,
                    "tax": 0,
                },
                {
                    "sku": "BK-ATLAS",
                    "quantity": 1,
                    "gross": 1899,
                    "discount": 302,
                    "net": 1597,
                    "tax": 171,
                },
                {
                    "sku": "KT-MUG",
                    "quantity": 1,
                    "gross": 1250,
                    "discount": 198,
                    "net": 1052,
                    "tax": 263,
                },
            ],
            "shipping": 595,
            "shipping_tax": 0,
            "net": 5744,
            "tax": 434,
            "total": 6178,
        },
    )


def test_a_fixed_coupon_is_worth_no_more_than_the_goods():
    expect(
        invoice_summary(order(("HW-HINGE", 1), number=64, coupon=FIVE_EURO)),
        {
            "number": "INV-00064",
            "lines": [{
                "sku": "HW-HINGE",
                "quantity": 1,
                "gross": 345,
                "discount": 345,
                "net": 0,
                "tax": 72,
            }],
            "shipping": 395,
            "shipping_tax": 0,
            "net": 395,
            "tax": 72,
            "total": 467,
        },
    )


def test_a_coupon_on_a_large_order():
    expect(
        invoice_summary(order(("KT-PAN", 3), number=65, coupon={"code": "FRIENDS", "cents": 700})),
        {
            "number": "INV-00065",
            "lines": [{
                "sku": "KT-PAN",
                "quantity": 3,
                "gross": 16470,
                "discount": 700,
                "net": 15770,
                "tax": 3459,
            }],
            "shipping": 0,
            "shipping_tax": 0,
            "net": 15770,
            "tax": 3459,
            "total": 19229,
        },
    )


def test_a_coupon_on_two_pans():
    expect(
        invoice_summary(order(("KT-PAN", 2), number=66, coupon=TEN_PERCENT)),
        {
            "number": "INV-00066",
            "lines": [{
                "sku": "KT-PAN",
                "quantity": 2,
                "gross": 10980,
                "discount": 1098,
                "net": 9882,
                "tax": 2306,
            }],
            "shipping": 895,
            "shipping_tax": 0,
            "net": 10777,
            "tax": 2306,
            "total": 13083,
        },
    )


def test_spreading_keeps_every_cent():
    assert sum(spread(500, [1250, 995, 649])) == 500
    assert spread(0, [3, 4]) == [0, 0]
    assert spread(10, []) == []


def test_a_coupon_has_one_kind_of_value():
    assert parse_coupon({"code": "HALF", "percent": 2.5}).percent == Decimal("2.5")
    with pytest.raises(BadOrder, match="HALF"):
        parse_coupon({"code": "HALF", "percent": 50, "cents": 100})
