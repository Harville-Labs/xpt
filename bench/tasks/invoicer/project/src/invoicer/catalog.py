from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    unit_cents: int
    category: str
    grams: int


GIFT_CARD = "gift-card"

ITEMS = {
    item.sku: item
    for item in (
        Item("BK-ATLAS", "Pocket atlas", 1899, "book", 420),
        Item("BK-NOVEL", "Paperback novel", 995, "book", 250),
        Item("GC-25", "Gift card 25", 2500, GIFT_CARD, 0),
        Item("HW-HINGE", "Brass hinge", 345, "hardware", 90),
        Item("HW-SCREW", "Wood screw", 7, "hardware", 4),
        Item("KT-MUG", "Stoneware mug", 1250, "kitchen", 380),
        Item("KT-PAN", "Cast iron pan", 5490, "kitchen", 2600),
        Item("TE-GREEN", "Green tea 100 g", 649, "food", 120),
    )
}


class UnknownItem(Exception):
    def __init__(self, sku: str):
        super().__init__(f"There is no item {sku!r} in the catalog.")


def find_item(sku: str) -> Item:
    try:
        return ITEMS[sku]
    except KeyError:
        raise UnknownItem(sku) from None
