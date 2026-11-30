from pathlib import Path

import pytest

from email_sorter.errors import ConfigError
from email_sorter.rules import file_version
from email_sorter.rules.edit import VersionConflict, read, save, to_tree

TEXT = (
    "# head\n"
    "News:\n"
    "  Tech:\n"
    "    - id: 1\n"
    "      from:\n"
    '        ends_with: ["@x.com", news@y.com]\n'
    "      subject:\n"
    "        regex: ['^a\\d$']\n"
    "Work:\n"
    "  - subject:\n"
    "      in: [Hi]\n"
)


def rules_file(tmp_path: Path, text: str = TEXT) -> Path:
    path = tmp_path / "rules.yaml"
    path.write_text(text)
    return path


def test_read_returns_the_version_of_the_bytes_and_assigns_missing_ids(tmp_path: Path) -> None:
    path = rules_file(tmp_path)
    doc, version = read(path)
    assert version == file_version(TEXT.encode())
    assert path.read_text() == TEXT
    assert to_tree(doc)[1]["children"] == [
        {"type": "rule", "id": 2, "predicates": {"subject": {"in": ["Hi"]}}}
    ]


def test_to_tree_shows_folders_and_rules_in_file_order_with_values_as_written(
    tmp_path: Path,
) -> None:
    doc, _ = read(rules_file(tmp_path))
    rule = {
        "type": "rule",
        "id": 1,
        "predicates": {
            "from": {"ends_with": ["@x.com", "news@y.com"]},
            "subject": {"regex": ["^a\\d$"]},
        },
    }
    assert to_tree(doc)[0] == {
        "type": "folder",
        "name": "News",
        "path": ["News"],
        "children": [
            {"type": "folder", "name": "Tech", "path": ["News", "Tech"], "children": [rule]}
        ],
    }
    assert [node["name"] for node in to_tree(doc)] == ["News", "Work"]


def test_read_raises_config_error_for_an_invalid_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        read(rules_file(tmp_path, "A: []\n"))


def test_save_writes_the_file_and_returns_the_version_of_what_it_wrote(tmp_path: Path) -> None:
    path = rules_file(tmp_path)
    doc, version = read(path)
    new_version = save(path, doc, version)
    assert path.read_text().count("id: 2") == 1
    assert new_version == file_version(path.read_bytes())
    assert new_version != version


def test_save_with_a_stale_version_raises_and_leaves_the_file(tmp_path: Path) -> None:
    path = rules_file(tmp_path)
    doc, version = read(path)
    path.write_text(TEXT + "# edited\n")
    with pytest.raises(VersionConflict):
        save(path, doc, version)
    assert path.read_text() == TEXT + "# edited\n"


def test_save_of_a_bad_regex_names_its_line_and_leaves_the_file(tmp_path: Path) -> None:
    path = rules_file(tmp_path)
    doc, version = read(path)
    doc["News"]["Tech"][0]["subject"]["regex"][0] = "("
    with pytest.raises(ConfigError, match=rf"{path}:8: ") as err:
        save(path, doc, version)
    assert "regex" in str(err.value)
    assert path.read_text() == TEXT
