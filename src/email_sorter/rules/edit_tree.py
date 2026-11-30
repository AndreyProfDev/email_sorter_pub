"""The six edit operations on a loaded rules tree, and the folder lookups they share."""

from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from email_sorter.rules.edit_comments import capture, restore
from email_sorter.rules.edit_fields import edit_predicates, new_rule
from email_sorter.rules.edit_ops import (
    AddRule,
    DeleteFolder,
    DeleteRule,
    EditError,
    MoveRule,
    RenameFolder,
    UpdateRule,
)
from email_sorter.rules.yaml_nodes import delete_key, rename_key

FolderPath = tuple[str, ...]
Rules = list[CommentedMap]


def add_rule(doc: CommentedMap, op: AddRule) -> None:
    """Append a new rule to a folder, creating the folders on the way."""
    rule = new_rule(_max_id(doc) + 1, op.predicates)
    _append(_ensure_folder(doc, op.folder_path), rule)


def update_rule(doc: CommentedMap, op: UpdateRule) -> None:
    """Edit a rule in place; move it to the end of another folder when `folder_path` differs."""
    path, rules, index = _find(doc, op.id)
    rule = rules[index]
    seq = _as_seq(rules)
    slots = capture(seq)
    edit_predicates(rule, op.predicates)
    restore(seq, slots, range(len(rules)))
    if op.folder_path is None or op.folder_path == path:
        return
    destination = _ensure_folder(doc, op.folder_path)
    _remove(doc, path, rules, index)
    _append(destination, rule)


def delete_rule(doc: CommentedMap, op: DeleteRule) -> None:
    """Delete a rule, and the folders it leaves empty."""
    path, rules, index = _find(doc, op.id)
    _remove(doc, path, rules, index)


def move_rule(doc: CommentedMap, op: MoveRule) -> None:
    """Swap a rule with its neighbour above or below it in the same folder."""
    _, rules, index = _find(doc, op.id)
    other = index - 1 if op.direction == "up" else index + 1
    if not 0 <= other < len(rules):
        msg = f"rule {op.id} is already the {'first' if op.direction == 'up' else 'last'}"
        raise EditError(msg)
    seq = _as_seq(rules)
    slots = capture(seq)
    rules[index], rules[other] = rules[other], rules[index]
    order = list(range(len(rules)))
    order[index], order[other] = other, index
    restore(seq, slots, order)


def rename_folder(doc: CommentedMap, op: RenameFolder) -> None:
    """Rename a folder in place; the name must be valid and not taken by a sibling."""
    parent, name = _parent_and_name(doc, op.folder_path)
    if not op.new_name or "/" in op.new_name:
        msg = f"folder name {op.new_name!r} must be a non-empty string without '/'"
        raise EditError(msg)
    if op.new_name in parent:
        msg = f"folder {op.new_name!r} already exists next to {name!r}"
        raise EditError(msg)
    rename_key(parent, name, op.new_name)


def delete_folder(doc: CommentedMap, op: DeleteFolder) -> None:
    """Delete a folder with everything under it, and the ancestors it leaves empty."""
    _parent_and_name(doc, op.folder_path)
    _delete_folder(doc, op.folder_path)


def _as_seq(rules: Rules) -> CommentedSeq:
    """View a folder's list of rules as the ruamel list it is."""
    seq: Any = rules
    return seq


def _append(rules: Rules, rule: CommentedMap) -> None:
    """Append a rule; the comment after the old last rule stays after the new one."""
    seq = _as_seq(rules)
    slots = capture(seq)
    rules.append(rule)
    restore(seq, slots, [*range(len(rules) - 1), None])


def _remove(doc: CommentedMap, path: FolderPath, rules: Rules, index: int) -> None:
    """Remove a rule; a folder it was the only rule of goes too, with its emptied ancestors."""
    if len(rules) == 1:
        _delete_folder(doc, path)
        return
    seq = _as_seq(rules)
    slots = capture(seq)
    del rules[index]
    restore(seq, slots, [i for i in range(len(rules) + 1) if i != index])


def _delete_folder(doc: CommentedMap, path: FolderPath) -> None:
    """Delete the folder at `path` and each ancestor it leaves empty.

    Raises EditError if that would empty the whole file, which `walk_folders` rejects.
    """
    depth = len(path)
    while depth > 1 and len(_node_at(doc, path[: depth - 1])) == 1:
        depth -= 1
    if depth == 1 and len(doc) == 1:
        msg = "cannot leave the rules file without a folder"
        raise EditError(msg)
    parent = _node_at(doc, path[: depth - 1])
    name = path[depth - 1]
    slots = capture(parent)
    position = list[object](parent).index(name)
    delete_key(parent, name)
    restore(parent, slots, [i for i in range(len(parent) + 1) if i != position])


def _add_key(parent: CommentedMap, key: str, value: object) -> None:
    """Add a key last; the comment after the old last value stays after the new one."""
    slots = capture(parent)
    parent[key] = value
    restore(parent, slots, [*range(len(parent) - 1), None])


def _lists(node: CommentedMap, prefix: FolderPath) -> list[tuple[FolderPath, Rules]]:
    """Return every folder of rules under `node` with its path, depth-first in file order."""
    items: Any = node
    found: list[tuple[FolderPath, Rules]] = []
    entries: list[tuple[str, Any]] = list(items.items())
    for name, value in entries:
        if isinstance(value, CommentedSeq):
            rules: Rules = value
            found.append(((*prefix, name), rules))
        else:
            found.extend(_lists(value, (*prefix, name)))
    return found


def _rules(doc: CommentedMap) -> list[tuple[FolderPath, Rules, int]]:
    """Return every rule as (its folder path, its folder's list, its index in that list)."""
    return [(path, seq, index) for path, seq in _lists(doc, ()) for index in range(len(seq))]


def _rule_id(rule: CommentedMap) -> int:
    """Return a rule's id."""
    items: Any = rule
    rule_id: int = items["id"]
    return rule_id


def _max_id(doc: CommentedMap) -> int:
    """Return the highest rule id in the tree, 0 when it holds none."""
    return max((_rule_id(seq[index]) for _, seq, index in _rules(doc)), default=0)


def _find(doc: CommentedMap, rule_id: int) -> tuple[FolderPath, Rules, int]:
    """Locate a rule by id, or raise EditError."""
    for path, seq, index in _rules(doc):
        if _rule_id(seq[index]) == rule_id:
            return path, seq, index
    msg = f"no rule with id {rule_id}"
    raise EditError(msg)


def _ensure_folder(doc: CommentedMap, path: FolderPath) -> Rules:
    """Return the list of rules at `path`, creating the missing folders along it."""
    parent = doc
    for depth, name in enumerate(path[:-1], start=1):
        if name not in parent:
            _add_key(parent, name, CommentedMap())
        items: Any = parent
        child: object = items[name]
        if not isinstance(child, CommentedMap):
            msg = f"folder {'/'.join(path[:depth])!r} holds rules, not subfolders"
            raise EditError(msg)
        parent = child
    if path[-1] not in parent:
        _add_key(parent, path[-1], CommentedSeq())
    last: Any = parent
    seq: object = last[path[-1]]
    if not isinstance(seq, CommentedSeq):
        msg = f"folder {'/'.join(path)!r} holds subfolders, not rules"
        raise EditError(msg)
    rules: Rules = seq
    return rules


def _parent_and_name(doc: CommentedMap, path: FolderPath) -> tuple[CommentedMap, str]:
    """Return the mapping that holds the folder at `path` and its name, or raise EditError."""
    parent = doc
    for depth, name in enumerate(path[:-1], start=1):
        items: Any = parent
        child: object = items.get(name)
        if child is None:
            msg = f"no folder {'/'.join(path[:depth])!r}"
            raise EditError(msg)
        if not isinstance(child, CommentedMap):
            msg = f"folder {'/'.join(path[:depth])!r} holds rules, not subfolders"
            raise EditError(msg)
        parent = child
    if path[-1] not in parent:
        msg = f"no folder {'/'.join(path)!r}"
        raise EditError(msg)
    return parent, path[-1]


def _node_at(doc: CommentedMap, path: FolderPath) -> CommentedMap:
    """Return the folder node at `path` (the document for the empty path).

    Typed as a mapping because its callers only take its size or delete a key from it.
    """
    node: Any = doc
    for name in path:
        node = node[name]
    folder: CommentedMap = node
    return folder
