from __future__ import annotations

from dataclasses import dataclass

from xpt.source import display_width

WIDTH = 100


@dataclass(frozen=True, slots=True)
class Node:
    """An expression to print: `head` alone, or a bracketed list of labelled children."""

    head: str
    children: tuple[tuple[str, Node], ...] = ()
    tail: str = ""
    space: str = ""

    def flat(self) -> str:
        if not self.children:
            return self.head + self.tail
        inner = ", ".join(label + child.flat() for label, child in self.children)
        return self.head + self.space + inner + self.space + self.tail


def render(node: Node, indent: str, unit: str, column: int) -> str:
    """Print `node` on one line when it fits, else one child per line with a trailing comma."""
    flat = node.flat()
    if not node.children or ("\n" not in flat and column + display_width(flat) < WIDTH):
        return flat
    inner = indent + unit
    lines = [node.head]
    for label, child in node.children:
        start = display_width(inner.replace("\t", "    ") + label)
        lines.append(f"{inner}{label}{render(child, inner, unit, start)},")
    return "\n".join([*lines, indent + node.tail])


def visible(literal: str, astral: str) -> str:
    """A string literal with escapes for what a reader or a parser would miss, such as a byte
    order mark, a direction override, or half of a surrogate pair."""
    return "".join(
        c if c.isprintable() else f"\\u{ord(c):04x}" if ord(c) <= 0xFFFF else astral.format(ord(c))
        for c in literal
    )
