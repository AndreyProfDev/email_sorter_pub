"""Check rule ids and give an id to every rule that has none."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap

from email_sorter.rules.yaml_nodes import at, insert_first, key_line


def assign_ids(nodes: Sequence[CommentedMap], path: Path) -> bool:
    """Number the rules without an `id` after the largest one; return whether any was added."""
    ids: set[int] = set()
    for node in nodes:
        node_any: Any = node
        items: dict[object, object] = node_any
        if "id" not in items:
            continue
        value = items["id"]
        # A YAML true/false is a bool, which subclasses int, so the exact type is tested.
        if type(value) is not int:
            raise at(path, key_line(node, "id"), f"id {value!r} must be an integer")
        if value in ids:
            raise at(path, key_line(node, "id"), f"duplicate id {value}")
        ids.add(value)
    next_id = max(ids, default=0) + 1
    missing = [node for node in nodes if "id" not in node]
    for node in missing:
        insert_first(node, "id", next_id)
        next_id += 1
    return bool(missing)
