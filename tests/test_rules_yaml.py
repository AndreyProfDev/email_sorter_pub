from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import MarkedYAMLError, YAMLError

from email_sorter.errors import ConfigError
from email_sorter.rules.yaml_nodes import (
    at,
    dump_document,
    error_line,
    insert_first,
    item_line,
    key_line,
    map_line,
    parse_text,
    read_document,
)


def test_read_document_returns_the_bytes_it_parsed(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_bytes(b"a: 1  # c\n")
    doc, data = read_document(path)
    assert data == b"a: 1  # c\n"
    assert doc == {"a": 1}


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    with pytest.raises(ConfigError) as err:
        read_document(path)
    assert str(err.value) == f"{path}: file not found"


def test_non_utf8_file_raises_config_error(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError, match="not valid UTF-8") as err:
        read_document(path)
    assert str(err.value).startswith(f"{path}: not valid UTF-8")


def test_duplicate_key_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text("a: 1\nb: 2\na: 3\n", encoding="utf-8")
    with pytest.raises(ConfigError) as err:
        read_document(path)
    assert str(err.value) == f"{path}:3: invalid YAML (DuplicateKeyError)"


def test_unclosed_bracket_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text("a: 1\nb: [1, 2\n", encoding="utf-8")
    with pytest.raises(ConfigError) as err:
        read_document(path)
    assert str(err.value).startswith(f"{path}:")
    assert str(err.value).endswith("(ParserError)")


def test_empty_file_loads_as_none(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text("", encoding="utf-8")
    assert read_document(path)[0] is None


def test_error_line_without_a_mark_is_none() -> None:
    assert error_line(YAMLError("no mark")) is None
    assert error_line(MarkedYAMLError(problem="p", problem_mark=None)) is None


def test_at_formats_with_and_without_a_line() -> None:
    path = Path("rules.yaml")
    assert str(at(path, 4, "bad")) == "rules.yaml:4: bad"
    assert str(at(path, None, "bad")) == "rules.yaml: bad"


def test_lines_are_one_based() -> None:
    doc: Any = parse_text("top:\n  a: 1\n  b:\n    - x\n    - y\n")
    inner: Any = doc["top"]
    seq: Any = inner["b"]
    assert isinstance(doc, CommentedMap)
    assert isinstance(inner, CommentedMap)
    assert isinstance(seq, CommentedSeq)
    assert key_line(doc, "top") == 1
    assert key_line(inner, "b") == 3
    assert map_line(inner) == 2
    assert item_line(seq, 1) == 5


def test_insert_first_keeps_comments_and_quotes_on_dump() -> None:
    text = 'f:\n  - from:  # why\n      in: ["A@x.com"]\n# tail\n'
    doc: Any = parse_text(text)
    rule = doc["f"][0]
    insert_first(rule, "id", 7)
    assert dump_document(doc) == (
        b'f:\n  - id: 7\n    from:  # why\n      in: ["A@x.com"]\n# tail\n'
    )


def test_long_values_are_not_folded() -> None:
    text = "k: " + "x" * 120 + "\n"
    assert dump_document(parse_text(text)) == text.encode()
