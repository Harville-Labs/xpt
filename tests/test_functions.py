"""The name of the function around a line, in each language's source."""

import pytest

from xpt.languages.functions import outline
from xpt.languages.table import for_path

TYPESCRIPT = """\
import a from "a"
const limit = 1

export function total(a: { x: number }, b = {}): { y: string } {
  if (a) {
    return b
  }
}
class Cart<T> extends Base {
  async add(item: T): Promise<void> {
    for (const x of item) { z() }
  }
  handler = async (e: Event) => {
    e()
  }
}
const rate = (n: number): number => {
  return n
}
describe("cart", () => {
  it("adds one", async () => {
    x()
  })
})
"""
GO = """\
package shop

func (c *Cart[T]) Add(x struct{ A int }) error {
	run(func() {
		c.n++
	})
	return nil
}

func Map[T any](
	n T,
) T {
	return n
}
"""
RUST = """\
use std::fmt;

impl<T: Buf> fmt::Display for Cart<T>
where
    T: Send,
{
    fn fmt(&self) -> u32 {
        match self { Cart { .. } => 1 }
    }
}
impl<'a> Buf for &'a mut Line {
    fn get(&self) {
        go()
    }
}
mod tests {
    fn works() {
        go()
    }
}
"""


@pytest.mark.parametrize(
    ("path", "text", "names"),
    [
        (
            "a.ts",
            TYPESCRIPT,
            {
                2: None,
                6: "total",
                11: "Cart.add",
                14: "Cart.handler",
                18: "rate",
                22: "cart.adds one",
            },
        ),
        ("a.go", GO, {1: None, 5: "Cart.Add", 7: "Cart.Add", 13: "Map"}),
        ("a.rs", RUST, {1: None, 8: "Cart::fmt", 13: "Line::get", 18: "tests::works"}),
    ],
)
def test_a_line_is_named_by_the_functions_and_types_around_it(
    path: str, text: str, names: dict[int, str | None]
):
    language = for_path(path)
    assert language is not None
    found = outline(text, language)
    assert {n: found.at(n) for n in names} == names


def test_lines_that_only_close_a_block_hold_no_code():
    language = for_path("a.go")
    assert language is not None
    assert sorted(outline(GO, language).code) == [1, 3, 4, 5, 7, 10, 11, 12, 13]
