import pytest
from pydantic import ValidationError

from email_sorter.rules.edit_ops import AddRule, DeleteFolder, OpRequest, UpdateRule

ADD = (
    '{"version": "v", "op": {"type": "add_rule", "folder_path": ["News", "Tech"],'
    ' "predicates": {"from": {"ends_with": ["@x.com"]}}}}'
)


def test_a_json_array_is_a_folder_path() -> None:
    req = OpRequest.model_validate_json(ADD)
    assert req.version == "v"
    assert isinstance(req.op, AddRule)
    assert req.op.folder_path == ("News", "Tech")
    assert req.op.predicates == {"from": {"ends_with": ["@x.com"]}}


def test_update_rule_folder_path_is_optional() -> None:
    raw = '{"version": "v", "op": {"type": "update_rule", "id": 3, "predicates": {}}}'
    op = OpRequest.model_validate_json(raw).op
    assert isinstance(op, UpdateRule)
    assert op.folder_path is None


def test_the_type_picks_the_model() -> None:
    raw = '{"version": "v", "op": {"type": "delete_folder", "folder_path": ["A"]}}'
    assert isinstance(OpRequest.model_validate_json(raw).op, DeleteFolder)


@pytest.mark.parametrize(
    "raw",
    [
        '{"version": "v", "op": {"type": "delete_rule", "id": "3"}}',
        '{"version": "v", "op": {"type": "nope", "id": 3}}',
        '{"version": "v", "op": {"type": "delete_rule", "id": 3, "extra": 1}}',
        '{"version": "v", "op": {"type": "delete_rule"}}',
        '{"version": "v", "op": {"type": "move_rule", "id": 3, "direction": "left"}}',
        '{"version": "v", "op": {"type": "delete_folder", "folder_path": []}}',
        ADD.replace("ends_with", "has"),
        ADD.replace('"from"', '"date"'),
        "not json",
    ],
)
def test_a_bad_request_is_a_validation_error(raw: str) -> None:
    with pytest.raises(ValidationError):
        OpRequest.model_validate_json(raw)
