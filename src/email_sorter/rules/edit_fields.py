"""Build a rule's mapping and edit its fields in place."""

from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from email_sorter.rules.edit_ops import Predicates
from email_sorter.rules.model import FIELDS
from email_sorter.rules.yaml_nodes import delete_key, flow_seq, move_key, set_values


def new_rule(rule_id: int, predicates: Predicates) -> CommentedMap:
    """Build a rule mapping: `id` first, then the fields in canonical order."""
    rule = CommentedMap()
    rule["id"] = rule_id
    for field in FIELDS:
        if field in predicates:
            rule[field] = _new_operators(predicates[field])
    return rule


def edit_predicates(rule: CommentedMap, predicates: Predicates) -> None:
    """Make a rule hold exactly `predicates`, keeping the nodes and quoting that stay."""
    items: Any = rule
    for field in [k for k in items if k != "id" and k not in predicates]:
        delete_key(rule, field)
    for field, operators in predicates.items():
        if field in rule:
            operator_node: CommentedMap = items[field]
            _edit_operators(operator_node, operators)
        else:
            rule[field] = _new_operators(operators)
    for field in (f for f in FIELDS if f in predicates):
        move_key(rule, field, len(rule))


def _new_operators(operators: dict[Any, list[str]]) -> CommentedMap:
    """Build a field's operator mapping with a one-line list per operator."""
    node = CommentedMap()
    for operator, values in operators.items():
        node[operator] = flow_seq(values)
    return node


def _edit_operators(node: CommentedMap, operators: dict[Any, list[str]]) -> None:
    """Make a field's operator mapping hold exactly `operators`."""
    items: Any = node
    for operator in [k for k in items if k not in operators]:
        delete_key(node, operator)
    for operator, values in operators.items():
        if operator in node:
            seq: CommentedSeq = items[operator]
            set_values(seq, values)
        else:
            node[operator] = flow_seq(values)
