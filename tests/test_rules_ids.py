from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml.comments import CommentedMap

from email_sorter.errors import ConfigError
from email_sorter.rules.ids import assign_ids
from email_sorter.rules.yaml_nodes import parse_text

PATH = Path("rules.yaml")


def nodes(text: str) -> list[CommentedMap]:
    """Load a YAML list of mappings."""
    seq: Any = parse_text(text)
    members: list[object] = [*seq]
    return [n for n in members if isinstance(n, CommentedMap)]


def ids(rules: list[CommentedMap]) -> list[object]:
    out: list[object] = []
    for rule in rules:
        rule_any: Any = rule
        items: dict[object, object] = rule_any
        out.append(items.get("id"))
    return out


def test_missing_ids_follow_the_largest_in_file_order() -> None:
    rules = nodes("- {a: 1}\n- {id: 2}\n- {a: 2}\n- {id: 5}\n- {a: 3}\n")
    assert assign_ids(rules, PATH) is True
    assert ids(rules) == [6, 2, 7, 5, 8]
    assert list(rules[0]) == ["id", "a"]


def test_no_existing_ids_start_at_one() -> None:
    rules = nodes("- {a: 1}\n- {a: 2}\n")
    assert assign_ids(rules, PATH) is True
    assert ids(rules) == [1, 2]


def test_all_ids_present_changes_nothing() -> None:
    rules = nodes("- {id: 4}\n- {id: 9}\n")
    assert assign_ids(rules, PATH) is False
    assert ids(rules) == [4, 9]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- {id: 1}\n- {id: 2}\n- {id: 1}\n", "rules.yaml:3: duplicate id 1"),
        ("- {a: 1}\n- {id: x}\n", "rules.yaml:2: id 'x' must be an integer"),
        ("- {id: true}\n", "rules.yaml:1: id True must be an integer"),
        ("- {id: 1.5}\n", "rules.yaml:1: id 1.5 must be an integer"),
    ],
)
def test_bad_ids_name_the_line(text: str, message: str) -> None:
    rules = nodes(text)
    with pytest.raises(ConfigError) as err:
        assign_ids(rules, PATH)
    assert str(err.value) == message
