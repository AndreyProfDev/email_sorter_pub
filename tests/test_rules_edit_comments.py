from pathlib import Path
from typing import Literal

from edit_helpers import edited, ids_in

from email_sorter.rules.edit import apply, read, save
from email_sorter.rules.edit_ops import (
    AddRule,
    DeleteFolder,
    DeleteRule,
    MoveRule,
    Op,
    UpdateRule,
)

R1_HEAD = "    # above rule 1\n"
R1_BODY = "    - id: 1\n      from:\n        in: [a@x.com]  # eol of rule 1\n"
R1_OUT = "      #     subject: commented out inside rule 1\n"
R2_HEAD = "    # above rule 2\n"
R2_BODY = (
    "    - id: 2\n      from:\n        in: [b@x.com]\n      subject:\n        contains: [deal]\n"
)
R3 = "    # above rule 3\n    - id: 3\n      body:\n        contains: [hello]\n"
WORK = "# above Work\nWork:\n  - id: 7\n    to:\n      in: [me@x.com]\n"
TEXT = (
    "# head\nNews:\n  # above Tech\n  Tech:\n"
    + (R1_HEAD + R1_BODY + R1_OUT)
    + (R2_HEAD + R2_BODY)
    + R3
    + WORK
    + "# end\n"
)
NEW_RULE = '- id: 8\n      to:\n        in: ["z@x.com"]\n'


def delete(rule_id: int) -> DeleteRule:
    return DeleteRule(type="delete_rule", id=rule_id)


def move(rule_id: int, direction: Literal["up", "down"]) -> MoveRule:
    return MoveRule(type="move_rule", id=rule_id, direction=direction)


def test_add_rule_leaves_every_comment_where_it_was(tmp_path: Path) -> None:
    op = AddRule(
        type="add_rule", folder_path=("News", "Tech"), predicates={"to": {"in": ["z@x.com"]}}
    )
    assert edited(tmp_path, op, TEXT) == TEXT.replace(WORK, "    " + NEW_RULE + WORK)
    assert ids_in(tmp_path, "News", "Tech") == [1, 2, 3, 8]


def test_add_rule_in_a_new_folder_keeps_the_comment_at_the_end_of_the_file(tmp_path: Path) -> None:
    op = AddRule(type="add_rule", folder_path=("Fun",), predicates={"to": {"in": ["z@x.com"]}})
    added = 'Fun:\n  - id: 8\n    to:\n      in: ["z@x.com"]\n'
    assert edited(tmp_path, op, TEXT) == TEXT.replace("# end\n", added + "# end\n")


def test_delete_the_middle_rule_keeps_the_comment_above_the_third(tmp_path: Path) -> None:
    out = edited(tmp_path, delete(2), TEXT)
    assert out == TEXT.replace(R2_HEAD + R2_BODY, "")
    assert R1_OUT + "    # above rule 3\n" in out
    assert ids_in(tmp_path, "News", "Tech") == [1, 3]


def test_delete_the_first_rule_keeps_the_comments_above_the_list_and_the_next_rule(
    tmp_path: Path,
) -> None:
    out = edited(tmp_path, delete(1), TEXT)
    assert out == TEXT.replace(R1_BODY + R1_OUT, "")


def test_delete_the_last_rule_keeps_the_comment_after_the_folder(tmp_path: Path) -> None:
    assert edited(tmp_path, delete(3), TEXT) == TEXT.replace(R3, "")


def test_move_the_third_rule_up_takes_its_comment_with_it(tmp_path: Path) -> None:
    out = edited(tmp_path, move(3, "up"), TEXT)
    assert out == TEXT.replace(R2_HEAD + R2_BODY + R3, R3 + R2_HEAD + R2_BODY)
    assert ids_in(tmp_path, "News", "Tech") == [1, 3, 2]


def test_move_the_second_rule_up_keeps_the_comment_under_the_folder_key(tmp_path: Path) -> None:
    out = edited(tmp_path, move(2, "up"), TEXT)
    swapped = R1_HEAD + R2_HEAD + R2_BODY + R1_BODY + R1_OUT
    assert out == TEXT.replace(R1_HEAD + R1_BODY + R1_OUT + R2_HEAD + R2_BODY, swapped)
    assert ids_in(tmp_path, "News", "Tech") == [2, 1, 3]


def test_move_a_rule_down_keeps_the_end_of_line_comment_on_its_line(tmp_path: Path) -> None:
    out = edited(tmp_path, move(1, "down"), TEXT)
    assert "        in: [a@x.com]  # eol of rule 1\n" + R1_OUT + R3 in out
    assert ids_in(tmp_path, "News", "Tech") == [2, 1, 3]


def test_delete_folder_keeps_the_comment_above_the_following_folder(tmp_path: Path) -> None:
    op = DeleteFolder(type="delete_folder", folder_path=("News",))
    assert edited(tmp_path, op, TEXT) == "# head\n" + WORK + "# end\n"


def test_update_dropping_the_last_field_keeps_the_comment_above_the_next_rule(
    tmp_path: Path,
) -> None:
    op = UpdateRule(type="update_rule", id=2, predicates={"from": {"in": ["b@x.com"]}})
    dropped = "      subject:\n        contains: [deal]\n"
    assert edited(tmp_path, op, TEXT) == TEXT.replace(dropped, "")


def test_update_moving_a_rule_to_a_new_folder_leaves_the_other_comments(tmp_path: Path) -> None:
    op = UpdateRule(
        type="update_rule",
        id=3,
        predicates={"body": {"contains": ["hello"]}},
        folder_path=("Fun",),
    )
    moved = "Fun:\n  - id: 3\n    body:\n      contains: [hello]\n"
    assert edited(tmp_path, op, TEXT) == TEXT.replace(R3, "").replace("# end\n", moved + "# end\n")


BLOCK = (
    "News:\n"
    "  Tech:\n"
    "    - id: 1\n"
    "      from:\n"
    "        in:\n"
    "          - a@x.com\n"
    "          - b@x.com\n"
    "    # above rule 2\n"
    "\n"
    "    - id: 2\n"
    "      to:\n"
    "        in:\n"
    "          - c@x.com\n"
    "    # after the last rule of Tech\n"
    "\n"
    "  # above Other\n"
    "  Other:\n"
    "    - id: 3\n"
    "      to:\n"
    "        in: [d@x.com]\n"
)


def test_a_comment_and_blank_line_after_a_block_list_move_with_the_rule_below(
    tmp_path: Path,
) -> None:
    first = BLOCK[BLOCK.index("    - id: 1") : BLOCK.index("    # above rule 2")]
    assert edited(tmp_path, delete(1), BLOCK) == BLOCK.replace(first, "")


def test_add_rule_leaves_the_comments_after_a_block_list_after_the_new_rule(
    tmp_path: Path,
) -> None:
    op = AddRule(
        type="add_rule", folder_path=("News", "Tech"), predicates={"to": {"in": ["z@x.com"]}}
    )
    after = "    # after the last rule of Tech\n"
    added = "    " + NEW_RULE.replace("id: 8", "id: 4")
    assert edited(tmp_path, op, BLOCK) == BLOCK.replace(after, added + after)


def edited_twice(tmp_path: Path, first: Op, second: Op, text: str) -> str:
    path = tmp_path / "rules.yaml"
    path.write_text(text)
    doc, version = read(path)
    apply(doc, first)
    apply(doc, second)
    save(path, doc, version)
    return path.read_text()


def test_a_second_edit_keeps_the_comment_the_first_moved_above_the_first_rule(
    tmp_path: Path,
) -> None:
    out = edited_twice(tmp_path, move(2, "up"), delete(3), TEXT)
    rules_1_2 = R1_HEAD + R1_BODY + R1_OUT + R2_HEAD + R2_BODY + R3
    assert out == TEXT.replace(
        rules_1_2, R1_HEAD + R2_HEAD + R2_BODY.rstrip("\n") + "\n" + R1_BODY + R1_OUT
    )
    assert ids_in(tmp_path, "News", "Tech") == [2, 1]


def test_a_rule_last_after_two_edits_keeps_its_commented_out_lines(tmp_path: Path) -> None:
    out = edited_twice(tmp_path, delete(2), delete(3), TEXT)
    assert out == TEXT.replace(R2_HEAD + R2_BODY + R3, "")
