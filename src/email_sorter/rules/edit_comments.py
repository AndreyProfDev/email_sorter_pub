"""Keep each full-line comment with the rule or folder it belongs to while items are changed.

The comment above item k moves with item k. The commented-out lines at the end of item k (indented
deeper than its start) stay with it. The comment above item 0 and the comment after the last item
stay where they are, above and after whatever is first and last.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from email_sorter.rules.yaml_comments import (
    Container,
    Line,
    item_column,
    put_after,
    put_before,
    take_after,
    take_before,
)


@dataclass
class Slots:
    """The comments of one container, taken out of its tree."""

    above: list[list[Line]]
    """`above[i]`: the comment above item i (for item 0, only what is in its own slot)."""
    own: list[list[Line]]
    """`own[i]`: the commented-out lines ending item i."""
    tail: list[Line]
    """The comment after the last item."""


def split_gap(lines: list[Line], column: int) -> tuple[list[Line], list[Line]]:
    """Split the comment lines between two siblings into (ending the first, above the second).

    The first part runs to the last non-blank line indented deeper than `column`, the siblings'
    start column.
    """
    last = max((i for i, (col, text) in enumerate(lines) if text and col > column), default=-1)
    return lines[: last + 1], lines[last + 1 :]


def capture(node: Container) -> Slots:
    """Take every full-line comment between the items of `node` out of its tree."""
    count = len(node)
    above = [take_before(node, i) for i in range(count)]
    own: list[list[Line]] = []
    tail: list[Line] = []
    for i in range(count):
        gap = take_after(node, i)
        if i + 1 < count:
            gap += above[i + 1]
        mine, rest = split_gap(gap, item_column(node, i)) if gap else ([], [])
        own.append(mine)
        if i + 1 < count:
            above[i + 1] = rest
        else:
            tail = rest
    return Slots(above, own, tail)


def restore(node: Container, slots: Slots, order: Sequence[int | None]) -> None:
    """Write the comments back after the items were changed.

    `order[j]` is the old index of the item now at position j, or None for a new item.
    """
    size = len(order)
    for j in range(size):
        old = order[j]
        # Old item 0 and a new item (None) carry nothing: the comment above item 0 stays at the top.
        lines = [] if not old else slots.above[old]
        if j == 0:
            lines = [*(slots.above[0] if slots.above else []), *lines]
        else:
            lines = [*_own(slots, order[j - 1]), *lines]
        put_before(node, j, lines)
    put_after(node, size - 1, [*_own(slots, order[-1]), *slots.tail])


def _own(slots: Slots, old: int | None) -> list[Line]:
    """Return the commented-out lines that end the item formerly at `old`."""
    return [] if old is None else slots.own[old]
