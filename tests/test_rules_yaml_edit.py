from typing import Any

from ruamel.yaml.comments import CommentedMap, CommentedSeq

from email_sorter.rules.yaml_nodes import (
    delete_key,
    dump_document,
    flow_seq,
    move_key,
    parse_text,
    rename_key,
    set_values,
)


def test_flow_seq_dumps_on_one_line_double_quoted() -> None:
    doc = CommentedMap()
    doc["ends_with"] = flow_seq(["@substack.com", "news@x.com"])
    assert dump_document(doc) == b'ends_with: ["@substack.com", "news@x.com"]\n'


def seq_doc(text: str) -> tuple[Any, CommentedSeq]:
    doc: Any = parse_text(text)
    return doc, doc["in"]


def test_set_values_keeps_the_style_of_each_kept_item() -> None:
    doc, seq = seq_doc("in: [news@x.com, \"a\", 'b']  # why\n")
    set_values(seq, ["b", "news@x.com", "new", "a"])
    assert dump_document(doc) == b'in: [\'b\', news@x.com, "new", "a"] # why\n'


def test_set_values_keeps_the_list_object_and_flow_style() -> None:
    doc, seq = seq_doc("in: [a, b]\n")
    set_values(seq, ["c"])
    assert doc["in"] is seq
    assert dump_document(doc) == b'in: ["c"]\n'


def test_delete_key_drops_its_comment_entry() -> None:
    doc: Any = parse_text("a: 1  # one\nb: 2\n")
    delete_key(doc, "a")
    assert "a" not in doc.ca.items
    doc["a"] = 3
    assert dump_document(doc) == b"b: 2\na: 3\n"


def test_delete_key_without_a_comment_entry() -> None:
    doc: Any = parse_text("a: 1\nb: 2\n")
    delete_key(doc, "a")
    assert dump_document(doc) == b"b: 2\n"


def test_rename_key_keeps_position_value_and_comment() -> None:
    doc: Any = parse_text("a: 1\nTech:  # why\n  - x: 1\nz: 2\n")
    rename_key(doc, "Tech", "Docs")
    assert list(doc) == ["a", "Docs", "z"]
    assert "Tech" not in doc.ca.items
    assert dump_document(doc) == b"a: 1\nDocs:  # why\n  - x: 1\nz: 2\n"


def test_move_key_keeps_value_and_comment() -> None:
    doc: Any = parse_text("a: 1\nb: 2  # why\nc: 3\n")
    move_key(doc, "c", 0)
    move_key(doc, "b", 0)
    assert dump_document(doc) == b"b: 2  # why\nc: 3\na: 1\n"


def test_rename_key_without_a_comment() -> None:
    doc: Any = parse_text("a: 1\nb: 2\n")
    rename_key(doc, "a", "c")
    assert dump_document(doc) == b"c: 1\nb: 2\n"
