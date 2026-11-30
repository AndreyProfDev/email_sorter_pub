"""`resolve_folders`, `get_details`, `move` and `OPS` against a fake Outlook namespace."""

import pytest
from fake_outlook import (
    FakeComError,
    FakeFolder,
    FakeItem,
    FakeNamespace,
    FakeRecipient,
    FakeStore,
)

from email_sorter.bridge_protocol import GetDetailsParams, MoveParams, ResolveFoldersParams
from email_sorter.bridge_server.ops import (
    OPS,
    OpContext,
    OpError,
    get_details,
    list_new,
    move,
    resolve_folders,
)


def _ctx(*stores: FakeStore) -> OpContext:
    return OpContext(namespace=FakeNamespace(list(stores)), com_error=FakeComError)


def _params(
    paths: list[list[str]], *, create: bool = False, store: str = "Work"
) -> ResolveFoldersParams:
    return {"store": store, "paths": paths, "create": create}


def _work(root: FakeFolder | None = None) -> FakeStore:
    return FakeStore("Work", "sid-work", root)


def test_unknown_store_lists_every_store_name() -> None:
    ctx = _ctx(_work(), FakeStore("Home", "sid-home"))
    with pytest.raises(OpError) as caught:
        resolve_folders(ctx, _params([["Inbox"]], store="?"))
    assert (caught.value.code, caught.value.message, caught.value.data) == (
        -32004,
        "unknown store '?'",
        ["Work", "Home"],
    )


def test_op_error_str_is_its_message() -> None:
    assert str(OpError(-1, "boom", None)) == "boom"


def test_store_matches_exactly_not_case_insensitively() -> None:
    ctx = _ctx(_work())
    with pytest.raises(OpError):
        resolve_folders(ctx, _params([], store="work"))


def test_second_store_is_found_by_display_name() -> None:
    ctx = _ctx(FakeStore("Home", "sid-home"), _work())
    assert resolve_folders(ctx, _params([])) == {"store_id": "sid-work", "folder_ids": []}


def test_child_found_case_insensitively_along_the_path() -> None:
    sub = FakeFolder("Receipts", "id-sub")
    inbox = FakeFolder("Inbox", "id-inbox", [sub])
    ctx = _ctx(_work(FakeFolder("root", "r", [FakeFolder("Other", "id-o"), inbox])))
    assert resolve_folders(ctx, _params([["INBOX"], ["inbox", "receipts"]])) == {
        "store_id": "sid-work",
        "folder_ids": ["id-inbox", "id-sub"],
    }
    assert inbox.Folders.added == []


def test_missing_folder_without_create_is_none_and_adds_nothing() -> None:
    root = FakeFolder("root", "r")
    ctx = _ctx(_work(root))
    assert resolve_folders(ctx, _params([["Nope", "Deeper"]])) == {
        "store_id": "sid-work",
        "folder_ids": [None],
    }
    assert root.Folders.added == []


def test_missing_folder_with_create_returns_the_added_entry_id() -> None:
    root = FakeFolder("root", "r")
    ctx = _ctx(_work(root))
    assert resolve_folders(ctx, _params([["New", "Sub"]], create=True)) == {
        "store_id": "sid-work",
        "folder_ids": ["id-new-Sub"],
    }
    assert root.Folders.added == ["New"]
    assert root.Folders.children[0].Folders.added == ["Sub"]


def test_add_failure_is_that_paths_error_and_the_other_path_still_resolves() -> None:
    root = FakeFolder("root", "r", add_errors={"Bad": "no such name"})
    ctx = _ctx(_work(root))
    assert resolve_folders(ctx, _params([["Bad"], ["Good"]], create=True)) == {
        "store_id": "sid-work",
        "folder_ids": [{"error": "no such name"}, "id-new-Good"],
    }


def test_no_paths_gives_store_id_and_empty_list() -> None:
    assert resolve_folders(_ctx(_work()), _params([])) == {
        "store_id": "sid-work",
        "folder_ids": [],
    }


_SMTP_TAG = "http://schemas.microsoft.com/mapi/proptag/0x39FE001F"


def _details_params(*entry_ids: str) -> GetDetailsParams:
    return {"store_id": "sid", "entry_ids": list(entry_ids)}


def test_details_keeps_to_and_cc_and_skips_bcc() -> None:
    ctx = _ctx()
    recipients = [
        FakeRecipient(1, "Ann", "/O=ann", "ann@x.org"),
        FakeRecipient(2, "Bob", "/O=bob", "bob@x.org"),
        FakeRecipient(3, "Cy", "/O=cy", "cy@x.org"),
    ]
    ctx.namespace.items["e1", "sid"] = FakeItem("hello", recipients)
    assert get_details(ctx, _details_params("e1")) == {
        "e1": {
            "recipients": [
                {"type": "to", "name": "Ann", "smtp": "ann@x.org"},
                {"type": "cc", "name": "Bob", "smtp": "bob@x.org"},
            ],
            "body": "hello",
        }
    }
    assert recipients[0].PropertyAccessor.tags == [_SMTP_TAG]
    assert ctx.namespace.item_lookups == [("e1", "sid")]


def test_details_falls_back_to_address_when_property_raises_or_is_empty() -> None:
    ctx = _ctx()
    recipients = [
        FakeRecipient(1, "Ann", "ann@fallback", FakeComError("no prop")),
        FakeRecipient(1, "Bob", "bob@fallback", ""),
        FakeRecipient(2, "Cy", "cy@fallback", None),
    ]
    ctx.namespace.items["e1", "sid"] = FakeItem("b", recipients)
    result = get_details(ctx, _details_params("e1"))
    assert result == {
        "e1": {
            "recipients": [
                {"type": "to", "name": "Ann", "smtp": "ann@fallback"},
                {"type": "to", "name": "Bob", "smtp": "bob@fallback"},
                {"type": "cc", "name": "Cy", "smtp": "cy@fallback"},
            ],
            "body": "b",
        }
    }


def test_details_item_gone_is_its_own_error_and_others_answer() -> None:
    ctx = _ctx()
    ctx.namespace.items["e2", "sid"] = FakeItem("two")
    assert get_details(ctx, _details_params("e1", "e2")) == {
        "e1": {"error": "item e1 gone"},
        "e2": {"recipients": [], "body": "two"},
    }


def _move_params(*moves: tuple[str, str]) -> MoveParams:
    return {
        "store_id": "sid",
        "moves": [{"entry_id": e, "folder_id": f} for e, f in moves],
    }


def test_three_moves_to_one_folder_look_the_folder_up_once() -> None:
    ctx = _ctx()
    target = FakeFolder("T", "f1")
    ctx.namespace.folders["f1", "sid"] = target
    items = {e: FakeItem() for e in ("a", "b", "c")}
    for entry_id, item in items.items():
        ctx.namespace.items[entry_id, "sid"] = item
    result = move(ctx, _move_params(("a", "f1"), ("b", "f1"), ("c", "f1")))
    assert result == {"a": "ok", "b": "ok", "c": "ok"}
    assert ctx.namespace.folder_lookups == [("f1", "sid")]
    assert [i.moved_to for i in items.values()] == [[target], [target], [target]]


def test_move_item_gone_is_its_error_and_the_rest_move() -> None:
    ctx = _ctx()
    ctx.namespace.folders["f1", "sid"] = FakeFolder("T", "f1")
    ctx.namespace.items["b", "sid"] = FakeItem()
    assert move(ctx, _move_params(("a", "f1"), ("b", "f1"))) == {
        "a": {"error": "item a gone"},
        "b": "ok",
    }


def test_move_item_failing_to_move_is_its_error() -> None:
    ctx = _ctx()
    ctx.namespace.folders["f1", "sid"] = FakeFolder("T", "f1")
    ctx.namespace.items["a", "sid"] = FakeItem(move_error="locked")
    ctx.namespace.items["b", "sid"] = FakeItem()
    assert move(ctx, _move_params(("a", "f1"), ("b", "f1"))) == {
        "a": {"error": "locked"},
        "b": "ok",
    }


def test_failing_folder_lookup_errors_its_items_after_one_call_and_others_move() -> None:
    ctx = _ctx()
    ctx.namespace.folders["f2", "sid"] = FakeFolder("T", "f2")
    for entry_id in ("a", "b", "c"):
        ctx.namespace.items[entry_id, "sid"] = FakeItem()
    result = move(ctx, _move_params(("a", "bad"), ("b", "bad"), ("c", "f2")))
    assert result == {
        "a": {"error": "no folder bad"},
        "b": {"error": "no folder bad"},
        "c": "ok",
    }
    assert ctx.namespace.folder_lookups == [("bad", "sid"), ("f2", "sid")]
    assert ctx.namespace.item_lookups == [("c", "sid")]


def test_ops_table_maps_each_method_to_its_required_keys_and_handler() -> None:
    assert {name: keys for name, (keys, _) in OPS.items()} == {
        "resolve_folders": frozenset({"store", "paths", "create"}),
        "list_new": frozenset({"store_id", "folder_id", "since"}),
        "get_details": frozenset({"store_id", "entry_ids"}),
        "move": frozenset({"store_id", "moves"}),
    }
    assert [OPS[n][1] for n in OPS] == [resolve_folders, list_new, get_details, move]
