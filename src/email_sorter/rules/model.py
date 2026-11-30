"""The parsed form of a rules file."""

import re
from dataclasses import dataclass
from typing import Literal

Field = Literal["from", "to", "cc", "subject", "body"]
Operator = Literal["in", "not_in", "contains", "not_contains", "starts_with", "ends_with", "regex"]

# Identity maps: they narrow a YAML string to its Literal type without a cast.
FIELDS: dict[str, Field] = {
    "from": "from",
    "to": "to",
    "cc": "cc",
    "subject": "subject",
    "body": "body",
}
OPERATORS: dict[str, Operator] = {
    "in": "in",
    "not_in": "not_in",
    "contains": "contains",
    "not_contains": "not_contains",
    "starts_with": "starts_with",
    "ends_with": "ends_with",
    "regex": "regex",
}


@dataclass(frozen=True)
class Predicate:
    """One operator on one mail field: any of `values` may satisfy it.

    `values` are casefolded. `patterns` holds the compiled regexes (as written, case-insensitive)
    for the `regex` operator and is empty for every other operator.
    """

    field: Field
    operator: Operator
    values: tuple[str, ...]
    patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class Rule:
    """A rule: a mail goes to `folder_path` when every predicate holds."""

    id: int
    folder_path: tuple[str, ...]
    predicates: tuple[Predicate, ...]
