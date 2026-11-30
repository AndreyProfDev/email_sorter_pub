from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml.comments import CommentedMap

from email_sorter.errors import ConfigError
from email_sorter.rules.model import Predicate, Rule
from email_sorter.rules.parser import parse_rule
from email_sorter.rules.yaml_nodes import parse_text

PATH = Path("rules.yaml")


def rule_node(text: str) -> CommentedMap:
    """Load `text`, a mapping on lines 1.., as a rule node."""
    node: Any = parse_text(text)
    assert isinstance(node, CommentedMap)
    return node


def parse(text: str) -> Rule:
    return parse_rule(rule_node(text), ("A", "B"), PATH)


def test_parses_ids_folder_path_and_casefolded_values() -> None:
    rule = parse('id: 3\nfrom:\n  ends_with: ["@Substack.COM", Foo]\nsubject:\n  not_in: [Bar]\n')
    assert rule == Rule(
        id=3,
        folder_path=("A", "B"),
        predicates=(
            Predicate("from", "ends_with", ("@substack.com", "foo"), ()),
            Predicate("subject", "not_in", ("bar",), ()),
        ),
    )


def test_several_operators_on_one_field_give_one_predicate_each() -> None:
    rule = parse("id: 1\nsubject:\n  contains: [a]\n  not_contains: [b]\n")
    assert [p.operator for p in rule.predicates] == ["contains", "not_contains"]


def test_regex_compiles_the_value_as_written() -> None:
    rule = parse('id: 1\nsubject:\n  regex: ["^\\\\S+$"]\n')
    (predicate,) = rule.predicates
    assert predicate.values == ("^\\s+$",)
    assert [p.pattern for p in predicate.patterns] == ["^\\S+$"]
    assert predicate.patterns[0].search("Abc")


def test_regex_is_case_insensitive() -> None:
    rule = parse("id: 1\nsubject:\n  regex: [abc]\n")
    assert rule.predicates[0].patterns[0].search("ABC")


def test_patterns_are_empty_for_other_operators() -> None:
    rule = parse("id: 1\nsubject:\n  contains: [abc]\n")
    assert rule.predicates[0].patterns == ()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("id: 1\n", "rules.yaml:1: rule has no field to test"),
        ("{}\n", "rules.yaml:1: rule has no field to test"),
        (
            "id: 1\nsubject: {}\n",
            "rules.yaml:2: field 'subject' needs a non-empty mapping of operators",
        ),
        (
            "id: 1\nsubject: x\n",
            "rules.yaml:2: field 'subject' needs a non-empty mapping of operators",
        ),
        ("id: 1\nsize:\n  in: [a]\n", "rules.yaml:2: unknown field 'size'"),
        ("id: 1\nsubject:\n  has: [a]\n", "rules.yaml:3: unknown operator 'has'"),
        (
            "id: 1\nsubject:\n  in: a\n",
            "rules.yaml:3: operator 'in' needs a non-empty list of strings",
        ),
        (
            "id: 1\nsubject:\n  in: []\n",
            "rules.yaml:3: operator 'in' needs a non-empty list of strings",
        ),
        (
            "id: 1\nsubject:\n  in: [a, 2]\n",
            "rules.yaml:3: operator 'in' needs a non-empty list of strings",
        ),
        (
            "id: 1\nsubject:\n  regex:\n    - ok\n    - '['\n",
            "rules.yaml:5: bad regex '[': unterminated character set at position 0",
        ),
    ],
)
def test_invalid_rules_name_the_line(text: str, message: str) -> None:
    with pytest.raises(ConfigError) as err:
        parse(text)
    assert str(err.value) == message
