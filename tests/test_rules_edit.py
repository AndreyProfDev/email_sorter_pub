from pathlib import Path

import pytest
from edit_helpers import SOLO, TEXT, edited, folder_of, ids_in
from ruamel.yaml.comments import CommentedMap

from email_sorter.rules.edit import EditError, apply, read, to_tree
from email_sorter.rules.edit_ops import AddRule, DeleteRule, MoveRule, UpdateRule


def test_add_rule_appends_max_plus_one_with_a_flow_list_in_canonical_field_order(
    tmp_path: Path,
) -> None:
    op = AddRule(
        type="add_rule",
        folder_path=("News", "Tech"),
        predicates={"subject": {"contains": ["x"]}, "from": {"ends_with": ["@substack.com"]}},
    )
    added = (
        "    - id: 8\n"
        "      from:\n"
        '        ends_with: ["@substack.com"]\n'
        "      subject:\n"
        '        contains: ["x"]\n'
    )
    assert edited(tmp_path, op) == TEXT.replace("Work:\n", added + "Work:\n")
    assert ids_in(tmp_path, "News", "Tech") == [1, 2, 3, 8]


def test_add_rule_counts_ids_from_the_highest_one_in_the_file(tmp_path: Path) -> None:
    op = AddRule(type="add_rule", folder_path=("Other",), predicates={"to": {"in": ["a@b.com"]}})
    edited(tmp_path, op, SOLO.replace("id: 1", "id: 4"))
    assert ids_in(tmp_path, "Other") == [5]


def test_add_rule_creates_missing_folders_shown_by_to_tree(tmp_path: Path) -> None:
    op = AddRule(
        type="add_rule", folder_path=("Fun", "Games"), predicates={"from": {"in": ["a@b.com"]}}
    )
    path = tmp_path / "rules.yaml"
    path.write_text(TEXT)
    doc, _ = read(path)
    apply(doc, op)
    rule = {"type": "rule", "id": 8, "predicates": {"from": {"in": ["a@b.com"]}}}
    assert to_tree(doc)[2] == {
        "type": "folder",
        "name": "Fun",
        "path": ["Fun"],
        "children": [
            {"type": "folder", "name": "Games", "path": ["Fun", "Games"], "children": [rule]}
        ],
    }


def test_update_rule_keeps_id_and_the_quoting_of_values_sent_back(tmp_path: Path) -> None:
    op = UpdateRule(
        type="update_rule",
        id=2,
        predicates={
            "subject": {"contains": ["deal", "sale"]},
            "from": {"in": ["c@d.com", "news@x.com", "a@b.com", "new@x.com"]},
        },
    )
    old = (
        "      from:\n"
        "        in: [news@x.com, 'a@b.com', \"c@d.com\"]\n"
        "        not_in: [spam@x.com]\n"
        "      subject:\n"
        "        contains: [deal]\n"
    )
    new = (
        "      from:\n"
        '        in: ["c@d.com", news@x.com, \'a@b.com\', "new@x.com"]\n'
        "      subject:\n"
        '        contains: [deal, "sale"]\n'
    )
    assert edited(tmp_path, op) == TEXT.replace(old, new)


def test_update_rule_drops_absent_fields_and_adds_a_new_operator(tmp_path: Path) -> None:
    op = UpdateRule(
        type="update_rule",
        id=2,
        predicates={"from": {"in": ["news@x.com", "a@b.com", "c@d.com"], "starts_with": ["z"]}},
    )
    old = "        not_in: [spam@x.com]\n      subject:\n        contains: [deal]\n"
    assert edited(tmp_path, op) == TEXT.replace(old, '        starts_with: ["z"]\n')


def test_update_rule_puts_a_new_field_in_canonical_order(tmp_path: Path) -> None:
    op = UpdateRule(
        type="update_rule",
        id=3,
        predicates={"body": {"contains": ["hello"]}, "from": {"in": ["a@b.com"]}},
    )
    old = "    - id: 3\n      body:\n"
    new = '    - id: 3\n      from:\n        in: ["a@b.com"]\n      body:\n'
    assert edited(tmp_path, op) == TEXT.replace(old, new)


def test_update_rule_reorders_fields_the_file_holds_in_reverse_canonical_order(
    tmp_path: Path,
) -> None:
    op = UpdateRule(
        type="update_rule",
        id=1,
        predicates={
            "body": {"contains": ["c"]},
            "subject": {"contains": ["b"]},
            "from": {"in": ["a@x.com"]},
        },
    )
    old = (
        "News:\n  - id: 1\n    body:\n      contains: [c]\n"
        "    subject:\n      contains: [b]\n    from:\n      in: [a@x.com]\n"
    )
    new = (
        "News:\n  - id: 1\n    from:\n      in: [a@x.com]\n"
        "    subject:\n      contains: [b]\n    body:\n      contains: [c]\n"
    )
    assert edited(tmp_path, op, old) == new


def test_update_rule_reordering_fields_keeps_the_full_line_comments_between_them(
    tmp_path: Path,
) -> None:
    op = UpdateRule(
        type="update_rule",
        id=1,
        predicates={
            "subject": {"contains": ["b"]},
            "from": {"in": ["a@x.com"]},
            "to": {"in": ["t@x.com"]},
        },
    )
    old = (
        "News:\n  - id: 1\n    subject:\n      contains: [b]\n    # n1\n"
        "    from:\n      in: [a@x.com]\n    # n2\n    to:\n      in: [t@x.com]\n    # n3\n"
    )
    new = (
        "News:\n  - id: 1\n    # n1\n    from:\n      in: [a@x.com]\n    # n2\n"
        "    to:\n      in: [t@x.com]\n    subject:\n      contains: [b]\n    # n3\n"
    )
    assert edited(tmp_path, op, old) == new


def test_update_rule_with_fields_already_in_order_leaves_the_comments_between_them(
    tmp_path: Path,
) -> None:
    op = UpdateRule(
        type="update_rule",
        id=1,
        predicates={
            "from": {"in": ["a@x.com"]},
            "to": {"in": ["t@x.com"]},
            "subject": {"contains": ["b"]},
        },
    )
    text = (
        "News:\n  - id: 1\n    from:\n      in: [a@x.com]  # eol\n    # n1\n"
        "    to:\n      in: [t@x.com]\n    # n2\n    subject:\n      contains: [b]\n    # n3\n"
    )
    assert edited(tmp_path, op, text) == text


def test_update_rule_with_its_own_folder_path_edits_in_place(tmp_path: Path) -> None:
    op = UpdateRule(
        type="update_rule",
        id=1,
        predicates={"from": {"ends_with": ["@x.com"]}},
        folder_path=("News", "Tech"),
    )
    assert edited(tmp_path, op) == TEXT


def test_update_rule_with_another_folder_moves_it_to_the_end_and_prunes_the_source(
    tmp_path: Path,
) -> None:
    op = UpdateRule(
        type="update_rule", id=1, predicates={"from": {"in": ["a@b.com"]}}, folder_path=("Work",)
    )
    work = "Work:\n  - id: 2\n    to:\n      in: [me@x.com]\n"
    assert edited(tmp_path, op, SOLO + work) == (
        work + '  - id: 1\n    from:\n      in: ["a@b.com"]\n'
    )


def test_update_rule_into_a_new_folder_prunes_the_emptied_folder_and_its_parent(
    tmp_path: Path,
) -> None:
    text = (
        "A:\n  B:\n    - id: 1\n      from:\n        in: [a@x.com]\n"
        "C:\n  - id: 2\n    to:\n      in: [b@x.com]\n"
    )
    op = UpdateRule(
        type="update_rule", id=1, predicates={"from": {"in": ["a@x.com"]}}, folder_path=("D",)
    )
    edited(tmp_path, op, text)
    assert folder_of(tmp_path) == {2: ("C",), 1: ("D",)}


def test_delete_rule_removes_it_and_leaves_its_neighbours(tmp_path: Path) -> None:
    assert "news@x.com" not in edited(tmp_path, DeleteRule(type="delete_rule", id=2))
    assert ids_in(tmp_path, "News", "Tech") == [1, 3]


def test_delete_rule_of_the_last_one_in_a_folder_removes_the_folder_and_empty_parents(
    tmp_path: Path,
) -> None:
    edited(tmp_path, DeleteRule(type="delete_rule", id=7))
    assert set(folder_of(tmp_path).values()) == {("News", "Tech")}
    text = (
        "A:\n  B:\n    - id: 1\n      to:\n        in: [a]\nC:\n  - id: 2\n    to:\n      in: [a]\n"
    )
    edited(tmp_path, DeleteRule(type="delete_rule", id=1), text)
    assert folder_of(tmp_path) == {2: ("C",)}


def test_delete_rule_of_an_unknown_id_names_it(tmp_path: Path) -> None:
    with pytest.raises(EditError, match="no rule with id 99"):
        edited(tmp_path, DeleteRule(type="delete_rule", id=99))


def test_delete_rule_that_is_the_only_one_raises(tmp_path: Path) -> None:
    with pytest.raises(EditError, match="without a folder"):
        edited(tmp_path, DeleteRule(type="delete_rule", id=1), SOLO)


def test_move_rule_up_and_down_changes_the_order_load_rules_returns(tmp_path: Path) -> None:
    edited(tmp_path, MoveRule(type="move_rule", id=3, direction="up"))
    assert ids_in(tmp_path, "News", "Tech") == [1, 3, 2]
    edited(tmp_path, MoveRule(type="move_rule", id=1, direction="down"))
    assert ids_in(tmp_path, "News", "Tech") == [2, 1, 3]


def test_move_rule_up_on_the_first_and_down_on_the_last_raise(tmp_path: Path) -> None:
    with pytest.raises(EditError, match=r"^rule 1 is already the first$"):
        edited(tmp_path, MoveRule(type="move_rule", id=1, direction="up"))
    with pytest.raises(EditError, match=r"^rule 3 is already the last$"):
        edited(tmp_path, MoveRule(type="move_rule", id=3, direction="down"))


def test_add_rule_to_an_empty_tree_gets_id_one() -> None:
    doc = CommentedMap()
    apply(doc, AddRule(type="add_rule", folder_path=("A",), predicates={"to": {"in": ["a"]}}))
    [folder] = to_tree(doc)
    assert folder["children"] == [{"type": "rule", "id": 1, "predicates": {"to": {"in": ["a"]}}}]
