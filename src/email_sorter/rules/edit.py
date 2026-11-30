"""Read a rules file as an editable tree, show it as JSON and save it back after a change."""

from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from email_sorter.atomic_write import write_atomic
from email_sorter.rules import edit_tree, file_version, parse_document
from email_sorter.rules.edit_ops import (
    AddRule,
    DeleteRule,
    EditError,
    MoveRule,
    Op,
    RenameFolder,
    UpdateRule,
    VersionConflict,
)
from email_sorter.rules.yaml_nodes import dump_document, parse_text, read_document

__all__ = ["EditError", "VersionConflict", "apply", "read", "save", "to_tree"]


def read(path: Path) -> tuple[CommentedMap, str]:
    """Return the validated tree of a rules file and the version of the bytes it came from.

    Ids the file lacked are added in memory and written by the next `save`.
    """
    doc, data = read_document(path)
    parse_document(doc, path)
    tree: Any = doc
    return tree, file_version(data)


def to_tree(doc: CommentedMap) -> list[dict[str, object]]:
    """Return the folders and rules of a tree as the JSON the page renders, in file order."""
    return _children(doc, ())


def _children(node: CommentedMap, prefix: tuple[str, ...]) -> list[dict[str, object]]:
    """Return one folder level: a node per subfolder, or a node per rule of a list."""
    items: Any = node
    out: list[dict[str, object]] = []
    entries: list[tuple[str, Any]] = list(items.items())
    for name, value in entries:
        path = (*prefix, name)
        if isinstance(value, CommentedSeq):
            rules: list[CommentedMap] = list(value)
            children = [_rule(rule) for rule in rules]
        else:
            children = _children(value, path)
        out.append({"type": "folder", "name": name, "path": list(path), "children": children})
    return out


def _rule(node: CommentedMap) -> dict[str, object]:
    """Return a rule as `{"type", "id", "predicates"}` with its values as written."""
    items: Any = node
    predicates = {
        field: {op: [str(v) for v in values] for op, values in operators.items()}
        for field, operators in items.items()
        if field != "id"
    }
    return {"type": "rule", "id": items["id"], "predicates": predicates}


def apply(doc: CommentedMap, op: Op) -> None:
    """Apply one operation to the tree in place; raises EditError when it does not apply."""
    match op:
        case AddRule():
            edit_tree.add_rule(doc, op)
        case UpdateRule():
            edit_tree.update_rule(doc, op)
        case DeleteRule():
            edit_tree.delete_rule(doc, op)
        case MoveRule():
            edit_tree.move_rule(doc, op)
        case RenameFolder():
            edit_tree.rename_folder(doc, op)
        case _:
            edit_tree.delete_folder(doc, op)


def save(path: Path, doc: CommentedMap, expected_version: str) -> str:
    """Write the tree to `path` and return the new version.

    Raises VersionConflict if the file is no longer at `expected_version`, and ConfigError if the
    tree to be written is invalid; in both cases nothing is written.
    """
    if file_version(path.read_bytes()) != expected_version:
        raise VersionConflict
    data = dump_document(doc)
    parse_document(parse_text(data.decode()), path)
    write_atomic(path, data)
    return file_version(data)
