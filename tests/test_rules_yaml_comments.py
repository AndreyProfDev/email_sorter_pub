from io import StringIO
from typing import Any

from ruamel.yaml import YAML

from email_sorter.rules.yaml_comments import put_after, put_before, take_after, take_before

yaml: Any = YAML()


def dump(doc: object) -> str:
    out = StringIO()
    yaml.dump(doc, out)
    return out.getvalue()


def test_take_before_empties_the_slot_so_a_second_take_finds_nothing() -> None:
    doc = yaml.load("- a\n- b\n")
    put_before(doc, 1, [(0, "# c")])
    assert take_before(doc, 1) == [(0, "# c")]
    assert doc.ca.items[1][1] is None
    assert take_before(doc, 1) == []
    assert dump(doc) == "- a\n- b\n"


def test_take_after_strips_the_comment_under_a_mapping_values_end_of_line_comment() -> None:
    doc = yaml.load("A:\n  - id: 1\n    f: 1  # eol\n    # after\nB: 1\n")
    assert take_after(doc, 0) == [(4, "# after")]
    assert dump(doc) == "A:\n- id: 1\n  f: 1    # eol\nB: 1\n"


def test_take_after_strips_the_comment_under_a_flow_sequence() -> None:
    doc = yaml.load("A:\n  - [1, 2]  # e\n    # after\nB: 1\n")
    assert take_after(doc, 0) == [(4, "# after")]
    assert dump(doc) == "A:\n- [1, 2]    # e\nB: 1\n"


def test_take_after_strips_the_comment_under_a_flow_sequence_that_is_the_item_itself() -> None:
    doc = yaml.load("A: [1, 2]  # e\n  # after\nB: 3\n")
    assert take_after(doc, 0) == [(2, "# after")]
    assert dump(doc) == "A: [1, 2]  # e\nB: 3\n"


def test_take_after_returns_the_comments_written_at_a_containers_end_with_their_columns() -> None:
    doc = yaml.load("A:\n  - id: 1\n    f: 1\n")
    put_after(doc["A"], 0, [(4, "# c")])
    assert take_after(doc["A"], 0) == [(4, "# c")]
    assert doc["A"][0].ca.end == []
