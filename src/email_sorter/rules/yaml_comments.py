"""The full-line comments between a container's items, read and written through ruamel's `ca`.

Beside `yaml_nodes`, this is the only module that touches ruamel's comment attributes. A comment
written above item k of a list or mapping lives in one of three places depending on the text around
it: the item's own slot, the last end-of-line comment inside item k-1, or the end of a container
inside item k-1. `take_*` removes the full-line comments from those places (end-of-line comments
stay) and `put_*` writes them back in one canonical place.
"""

from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import CommentMark
from ruamel.yaml.tokens import CommentToken

Container = CommentedMap | CommentedSeq
Line = tuple[int, str]
"""One comment line: its column and its text without the newline ("" for a blank line)."""

# `ruamel` places a list item's value two columns right of its dash (`- `).
DASH_WIDTH = 2


def item_column(node: Container, i: int) -> int:
    """Return the column where item `i` starts: the dash of a list item, the key of a folder."""
    n: Any = node
    if isinstance(node, CommentedSeq):
        dash: int = n.lc.item(i)[1] - DASH_WIDTH
        return dash
    key: int = n.lc.key(_slot_key(node, i))[1]
    return key


def take_before(node: Container, i: int) -> list[Line]:
    """Remove and return the comment lines held in item `i`'s own slot."""
    n: Any = node
    entry: Any = n.ca.items.get(_slot_key(node, i))
    if not entry or not entry[1]:
        return []
    tokens: list[CommentToken] = entry[1]
    entry[1] = None
    return [line for t in tokens for line in _lines(t.value, t.start_mark.column)]


def put_before(node: Container, i: int, lines: list[Line]) -> None:
    """Write comment lines into item `i`'s own slot, above the item."""
    if lines:
        n: Any = node
        entry: list[Any] = n.ca.items.setdefault(_slot_key(node, i), [None, None, None, None])
        entry[1] = _tokens(lines)


def take_after(node: Container, i: int) -> list[Line]:
    """Remove and return the full-line comments that follow item `i`'s last line.

    They are found after the end-of-line comment of its deepest last child and at the end of each
    container on the way down; an end-of-line comment itself stays where it is.
    """
    holders: list[tuple[Any, int]] = []
    ends: list[list[Line]] = []
    child = _child(node, i)
    while isinstance(child, CommentedMap | CommentedSeq) and len(child) > 0:
        ends.append(_take_end(child))
        child = _descend(child, holders)
    lines: list[Line] = []
    for holder, index in holders:
        token = holder[index]
        if isinstance(token, CommentToken):
            # A token held in two places is split once: its second visit finds no `rest`.
            head, _, rest = token.value.partition("\n")
            lines = _lines(rest, None) + lines
            token.value = f"{head}\n"
            if not head.strip():
                holder[index] = None
    return lines + [line for end in reversed(ends) for line in end]


def put_after(node: Container, i: int, lines: list[Line]) -> None:
    """Write comment lines at the end of item `i`, after its last line."""
    if lines:
        child: Any = _child(node, i)
        if child.ca.comment is None:
            child.ca.comment = [None, None]
        child.ca.end = _tokens(lines)


def _take_end(node: Container) -> list[Line]:
    """Remove and return the comment lines held at the end of a container."""
    n: Any = node
    tokens: list[CommentToken] = n.ca.end or []
    n.ca.end = []
    return [line for t in tokens for line in _lines(t.value, t.start_mark.column)]


def _slot_key(node: Container, i: int) -> object:
    """Return the key `ca.items` uses for item `i`: its index in a list, its key in a mapping."""
    if isinstance(node, CommentedSeq):
        return i
    n: Any = node
    key: object = list(n)[i]
    return key


def _child(node: Container, i: int) -> object:
    """Return item `i`'s value."""
    n: Any = node
    child: object = n[_slot_key(node, i)]
    return child


def _descend(node: Container, holders: list[tuple[Any, int]]) -> object:
    """Record where `node`'s last child keeps its comment token and return that child."""
    n: Any = node
    if isinstance(node, CommentedMap):
        last: object = list(n)[-1]
        if last in n.ca.items:
            holders.append((n.ca.items[last], 2))
        return n[last]
    if n.fa.flow_style() and n.ca.comment:
        holders.append((n.ca.comment, 0))
        return None
    last_index = len(node) - 1
    if last_index in n.ca.items:
        holders.append((n.ca.items[last_index], 0))
    return n[last_index]


def _lines(text: str, first_column: int | None) -> list[Line]:
    """Split comment text into lines; `first_column` is the column of its first line, if known."""
    return [
        (
            first_column if n == 0 and first_column is not None else len(p) - len(p.lstrip()),
            p.strip(),
        )
        for n, p in enumerate(text.splitlines())
    ]


def _tokens(lines: list[Line]) -> list[CommentToken]:
    """Build one comment token per line."""
    return [CommentToken(f"{text}\n", CommentMark(column)) for column, text in lines]
