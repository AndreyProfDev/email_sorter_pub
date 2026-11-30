"""Rules file: parse, validate, give every rule an id and return the rules in evaluation order."""

import hashlib
from pathlib import Path

from email_sorter.atomic_write import write_atomic
from email_sorter.rules.folders import walk_folders
from email_sorter.rules.ids import assign_ids
from email_sorter.rules.model import Rule
from email_sorter.rules.parser import parse_rule
from email_sorter.rules.yaml_nodes import dump_document, read_document


def parse_document(doc: object, path: Path) -> tuple[tuple[Rule, ...], bool]:
    """Validate a parsed rules tree and return its rules and whether ids were added to it.

    Raises ConfigError if the tree has any error.
    """
    placed = walk_folders(doc, path)
    changed = assign_ids([node for _, node in placed], path)
    rules = tuple(parse_rule(node, folder, path) for folder, node in placed)
    return rules, changed


def file_version(data: bytes) -> str:
    """Return the version of a rules file's bytes: their SHA-256 hex digest."""
    return hashlib.sha256(data).hexdigest()


def load_rules(path: Path) -> tuple[Rule, ...]:
    """Load the rules file, write back any ids it lacked, and return its rules in file order.

    Raises ConfigError, without writing, if the file has any error.
    """
    doc, _ = read_document(path)
    rules, changed = parse_document(doc, path)
    if changed:
        write_atomic(path, dump_document(doc))
    return rules
