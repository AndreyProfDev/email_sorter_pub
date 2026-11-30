"""Turn one rule mapping from the YAML tree into a validated Rule."""

import re
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap

from email_sorter.rules.model import FIELDS, OPERATORS, Field, Operator, Predicate, Rule
from email_sorter.rules.yaml_nodes import at, item_line, key_line, map_line


def parse_rule(node: CommentedMap, folder_path: tuple[str, ...], path: Path) -> Rule:
    """Validate one rule mapping and return it; its `id` must already be set."""
    node_any: Any = node
    items: dict[object, object] = node_any
    predicates: list[Predicate] = []
    for key, value in items.items():
        if key == "id":
            continue
        field = FIELDS.get(str(key))
        if field is None:
            raise at(path, key_line(node, key), f"unknown field {key!r}")
        predicates.extend(_parse_field(node, key, field, value, path))
    if not predicates:
        raise at(path, map_line(node), "rule has no field to test")
    rule_id: Any = items["id"]
    return Rule(id=rule_id, folder_path=folder_path, predicates=tuple(predicates))


def _parse_field(
    node: CommentedMap, key: object, field: Field, value: object, path: Path
) -> list[Predicate]:
    """Parse the operator mapping under one field key."""
    if not isinstance(value, CommentedMap) or not value:
        raise at(
            path, key_line(node, key), f"field {field!r} needs a non-empty mapping of operators"
        )
    value_any: Any = value
    operators: dict[object, object] = value_any
    predicates: list[Predicate] = []
    for op_key, values in operators.items():
        operator = OPERATORS.get(str(op_key))
        if operator is None:
            raise at(path, key_line(value, op_key), f"unknown operator {op_key!r}")
        texts = _strings(values)
        if texts is None:
            raise at(
                path,
                key_line(value, op_key),
                f"operator {operator!r} needs a non-empty list of strings",
            )
        predicates.append(_predicate(field, operator, texts, values, path))
    return predicates


def _predicate(
    field: Field, operator: Operator, texts: list[str], seq_node: object, path: Path
) -> Predicate:
    """Build a Predicate, compiling the values as regexes for the `regex` operator."""
    patterns: list[re.Pattern[str]] = []
    if operator == "regex":
        seq: Any = seq_node
        for i, text in enumerate(texts):
            try:
                patterns.append(re.compile(text, re.IGNORECASE))
            except re.error as err:
                raise at(path, item_line(seq, i), f"bad regex {text!r}: {err}") from err
    return Predicate(
        field=field,
        operator=operator,
        values=tuple(t.casefold() for t in texts),
        patterns=tuple(patterns),
    )


def _strings(value: object) -> list[str] | None:
    """Return `value` if it is a non-empty list of strings, else None."""
    raw: Any = value
    if not isinstance(value, list):
        return None
    items: list[object] = [*raw]
    texts = [v for v in items if isinstance(v, str)]
    return texts if items and len(texts) == len(items) else None
