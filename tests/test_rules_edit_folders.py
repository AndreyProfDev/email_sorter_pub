from pathlib import Path

import pytest
from edit_helpers import SOLO, TEXT, edited, folder_of

from email_sorter.rules.edit import EditError
from email_sorter.rules.edit_ops import (
    AddRule,
    DeleteFolder,
    Op,
    RenameFolder,
    UpdateRule,
)


def test_rename_folder_keeps_its_position(tmp_path: Path) -> None:
    op = RenameFolder(type="rename_folder", folder_path=("News",), new_name="Mail")
    assert edited(tmp_path, op) == TEXT.replace("News:", "Mail:")
    nested = RenameFolder(type="rename_folder", folder_path=("News", "Tech"), new_name="Z")
    assert edited(tmp_path, nested) == TEXT.replace("Tech:", "Z:")


@pytest.mark.parametrize("new_name", ["", "a/b", "Work", "News"])
def test_rename_folder_to_an_invalid_or_taken_name_raises(tmp_path: Path, new_name: str) -> None:
    op = RenameFolder(type="rename_folder", folder_path=("News",), new_name=new_name)
    with pytest.raises(EditError):
        edited(tmp_path, op)


def test_delete_folder_removes_everything_under_it_and_empty_ancestors(tmp_path: Path) -> None:
    edited(tmp_path, DeleteFolder(type="delete_folder", folder_path=("News", "Tech")))
    assert folder_of(tmp_path) == {7: ("Work",)}


DEEP = (
    "Top:\n"
    "  Mid:\n"
    "    Leaf:\n"
    "      - id: 11\n"
    "        to:\n"
    "          in: [a@x.com]\n"
    "  Extra:\n"
    "    - id: 12\n"
    "      to:\n"
    "        in: [b@x.com]\n"
    "Other:\n"
    "  - id: 13\n"
    "    to:\n"
    "      in: [c@x.com]\n"
)


def test_delete_folder_stops_at_the_first_ancestor_that_has_other_children(
    tmp_path: Path,
) -> None:
    edited(tmp_path, DeleteFolder(type="delete_folder", folder_path=("Top", "Mid", "Leaf")), DEEP)
    assert folder_of(tmp_path) == {12: ("Top", "Extra"), 13: ("Other",)}


def test_rename_folder_errors_name_the_problem(tmp_path: Path) -> None:
    empty = RenameFolder(type="rename_folder", folder_path=("News",), new_name="")
    with pytest.raises(EditError, match=r"^folder name '' must be a non-empty string without '/'$"):
        edited(tmp_path, empty)
    taken = RenameFolder(type="rename_folder", folder_path=("News",), new_name="Work")
    with pytest.raises(EditError, match=r"^folder 'Work' already exists next to 'News'$"):
        edited(tmp_path, taken)


@pytest.mark.parametrize(
    ("folder_path", "message"),
    [
        (("Nope",), "no folder 'Nope'"),
        (("News", "Nope"), "no folder 'News/Nope'"),
        (("Nope", "Deeper"), "no folder 'Nope'"),
        (("News", "Nope", "Deeper"), "no folder 'News/Nope'"),
        (("Work", "Deeper"), "folder 'Work' holds rules, not subfolders"),
        (("News", "Tech", "Deeper"), "folder 'News/Tech' holds rules, not subfolders"),
    ],
)
def test_rename_of_a_bad_path_names_the_missing_or_rule_holding_folder(
    tmp_path: Path, folder_path: tuple[str, ...], message: str
) -> None:
    op = RenameFolder(type="rename_folder", folder_path=folder_path, new_name="x")
    with pytest.raises(EditError, match=f"^{message}$"):
        edited(tmp_path, op)


@pytest.mark.parametrize(
    ("folder_path", "message"),
    [
        (("Work", "Sub"), "folder 'Work' holds rules, not subfolders"),
        (("News", "Tech", "Sub"), "folder 'News/Tech' holds rules, not subfolders"),
        (("News",), "folder 'News' holds subfolders, not rules"),
        (("Top", "Mid"), "folder 'Top/Mid' holds subfolders, not rules"),
    ],
)
def test_add_rule_into_a_wrong_kind_of_folder_names_it(
    tmp_path: Path, folder_path: tuple[str, ...], message: str
) -> None:
    op = AddRule(type="add_rule", folder_path=folder_path, predicates={"to": {"in": ["a"]}})
    with pytest.raises(EditError, match=f"^{message}$"):
        edited(tmp_path, op, DEEP + TEXT)


def test_delete_folder_of_the_only_top_level_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(EditError, match=r"^cannot leave the rules file without a folder$"):
        edited(tmp_path, DeleteFolder(type="delete_folder", folder_path=("News",)), SOLO)


@pytest.mark.parametrize(
    "op",
    [
        AddRule(type="add_rule", folder_path=("News",), predicates={"to": {"in": ["a"]}}),
        AddRule(type="add_rule", folder_path=("Work", "Sub"), predicates={"to": {"in": ["a"]}}),
        DeleteFolder(type="delete_folder", folder_path=("Nope",)),
        DeleteFolder(type="delete_folder", folder_path=("Nope", "Deeper")),
        DeleteFolder(type="delete_folder", folder_path=("Work", "Deeper")),
        RenameFolder(type="rename_folder", folder_path=("Nope",), new_name="x"),
        UpdateRule(
            type="update_rule", id=7, predicates={"to": {"in": ["a"]}}, folder_path=("News",)
        ),
    ],
)
def test_structure_violations_raise_edit_error(tmp_path: Path, op: Op) -> None:
    with pytest.raises(EditError):
        edited(tmp_path, op)
