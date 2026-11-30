"""Walk the folder tree of a rules document and collect every rule mapping with its folder."""

from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from email_sorter.rules.yaml_nodes import at, item_line, key_line

_NEEDS = "needs a mapping of subfolders or a non-empty list of rules"


def walk_folders(doc: object, path: Path) -> list[tuple[tuple[str, ...], CommentedMap]]:
    """Return each rule mapping with its folder path, depth-first in file order."""
    if not isinstance(doc, CommentedMap) or not doc:
        raise at(path, 1, "rules file must be a non-empty mapping of folders")
    found: list[tuple[tuple[str, ...], CommentedMap]] = []
    _walk(doc, (), path, found)
    return found


def _walk(
    node: CommentedMap,
    prefix: tuple[str, ...],
    path: Path,
    found: list[tuple[tuple[str, ...], CommentedMap]],
) -> None:
    """Visit one folder mapping, appending the rules of it and its subfolders to `found`."""
    node_any: Any = node
    items: dict[object, object] = node_any
    for key, value in items.items():
        line = key_line(node, key)
        if not isinstance(key, str) or not key or "/" in key:
            raise at(path, line, f"folder name {key!r} must be a non-empty string without '/'")
        folder = (*prefix, key)
        label = "/".join(folder)
        if isinstance(value, CommentedMap) and value:
            _walk(value, folder, path, found)
        elif isinstance(value, CommentedSeq) and value:
            found.extend((folder, rule) for rule in _rules(value, label, path))
        else:
            raise at(path, line, f"folder {label!r} {_NEEDS}")


def _rules(seq: CommentedSeq, label: str, path: Path) -> list[CommentedMap]:
    """Return the items of a folder's list, each of which must be a mapping."""
    seq_any: Any = seq
    members: list[object] = [*seq_any]
    rules: list[CommentedMap] = []
    for i, item in enumerate(members):
        if not isinstance(item, CommentedMap):
            raise at(path, item_line(seq, i), f"folder {label!r} lists an item that is not a rule")
        rules.append(item)
    return rules
