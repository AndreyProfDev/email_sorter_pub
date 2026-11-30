import shutil
from pathlib import Path

import pytest

from email_sorter.errors import ConfigError
from email_sorter.rules import file_version, load_rules, parse_document
from email_sorter.rules.yaml_nodes import dump_document, parse_text

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_document_returns_rules_and_whether_ids_were_added() -> None:
    doc = parse_text("A:\n  - id: 4\n    subject:\n      in: [x]\n  - subject:\n      in: [y]\n")
    rules, changed = parse_document(doc, Path("rules.yaml"))
    assert [r.id for r in rules] == [4, 5]
    assert changed is True
    assert b"id: 5" in dump_document(doc)
    _, again = parse_document(doc, Path("rules.yaml"))
    assert again is False


def test_file_version_is_the_sha256_hex_of_the_bytes() -> None:
    assert file_version(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def copy_input(tmp_path: Path) -> Path:
    target = tmp_path / "rules.yaml"
    shutil.copyfile(FIXTURES / "rules_input.yaml", target)
    return target


def test_ids_are_assigned_and_the_round_trip_is_byte_identical(tmp_path: Path) -> None:
    target = copy_input(tmp_path)
    rules = load_rules(target)
    assert target.read_bytes() == (FIXTURES / "rules_expected.yaml").read_bytes()
    assert [r.id for r in rules] == [2, 6, 5, 7, 8]
    assert [r.folder_path for r in rules] == [
        ("Newsletters", "Tech"),
        ("Newsletters", "Tech"),
        ("Newsletters", "Other"),
        ("Work",),
        ("Work",),
    ]


def test_long_regex_value_is_kept_on_one_line(tmp_path: Path) -> None:
    target = copy_input(tmp_path)
    load_rules(target)
    assert any(len(line) > 120 for line in target.read_text().splitlines())


def test_second_run_makes_no_write(tmp_path: Path) -> None:
    target = copy_input(tmp_path)
    first = load_rules(target)
    before = target.stat()
    second = load_rules(target)
    after = target.stat()
    assert second == first
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_regex_from_the_file_matches_a_capitalised_subject(tmp_path: Path) -> None:
    target = tmp_path / "rules.yaml"
    target.write_text('A:\n  - subject:\n      regex: ["^\\\\S+$"]\n')
    (rule,) = load_rules(target)
    assert rule.predicates[0].patterns[0].search("Abc")


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    target = tmp_path / "nope.yaml"
    with pytest.raises(ConfigError) as err:
        load_rules(target)
    assert str(err.value) == f"{target}: file not found"


def test_a_file_with_an_error_is_never_rewritten(tmp_path: Path) -> None:
    target = tmp_path / "rules.yaml"
    text = "A:\n  - subject:\n      in: [x]\n  - subject:\n      has: [x]\n"
    target.write_text(text)
    with pytest.raises(ConfigError) as err:
        load_rules(target)
    assert str(err.value) == f"{target}:5: unknown operator 'has'"
    assert target.read_text() == text


def test_folder_error_names_the_file(tmp_path: Path) -> None:
    target = tmp_path / "rules.yaml"
    target.write_text("")
    with pytest.raises(ConfigError) as err:
        load_rules(target)
    assert str(err.value) == f"{target}:1: rules file must be a non-empty mapping of folders"


def test_duplicate_id_error_names_the_file(tmp_path: Path) -> None:
    target = tmp_path / "rules.yaml"
    target.write_text(
        "A:\n  - id: 1\n    subject:\n      in: [x]\n  - id: 1\n    subject:\n      in: [y]\n"
    )
    with pytest.raises(ConfigError) as err:
        load_rules(target)
    assert str(err.value) == f"{target}:5: duplicate id 1"
