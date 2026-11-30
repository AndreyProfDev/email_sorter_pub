import json
from typing import Any

import pytest
from fake_transport import FakeTransport, Responder, err, ok

from email_sorter.bridge.client import Bridge, BridgeClient
from email_sorter.bridge.transport import Transport
from email_sorter.bridge_protocol import MoveEntry
from email_sorter.errors import BridgeError


class Starter:
    """Hands out one fake transport per start, in order."""

    def __init__(self, *scripts: list[Responder | BridgeError]) -> None:
        self.transports = [FakeTransport(script) for script in scripts]
        self.starts = 0

    def __call__(self) -> Transport:
        self.starts += 1
        return self.transports[self.starts - 1]

    def sent(self, index: int = 0) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.transports[index].written]


def resolved(ids: list[Any]) -> Responder:
    return ok({"store_id": "S", "folder_ids": ids})


def test_ping_returns_result() -> None:
    starter = Starter([ok({"pong": True})])
    assert BridgeClient(starter, "Store").ping() == {"pong": True}
    assert starter.sent()[0]["method"] == "ping"


def test_resolve_folders_reply_of_another_length_is_an_error() -> None:
    client = BridgeClient(Starter([resolved(["f1", "f2"])]), "Store")
    with pytest.raises(BridgeError, match="sent 1 paths, got 2 ids"):
        client.resolve_folders([("A",)], create=False)


def test_resolve_folders_short_reply_is_an_error_and_caches_nothing() -> None:
    starter = Starter([resolved(["f1"]), resolved(["f1", "f2"])])
    client = BridgeClient(starter, "Store")
    with pytest.raises(BridgeError, match="sent 2 paths, got 1 ids"):
        client.resolve_folders([("A",), ("B",)], create=False)
    assert client.resolve_folders([("A",), ("B",)], create=False) == ["f1", "f2"]
    assert [m["params"]["paths"] for m in starter.sent()] == [[["A"], ["B"]]] * 2


def test_resolve_folders_params_and_result() -> None:
    starter = Starter([resolved(["f1", None, {"error": "bad"}])])
    client = BridgeClient(starter, "Store")
    paths = [("A", "B"), ("C",), ("D",)]
    assert client.resolve_folders(paths, create=True) == ["f1", None, {"error": "bad"}]
    assert starter.sent()[0]["params"] == {
        "store": "Store",
        "paths": [["A", "B"], ["C"], ["D"]],
        "create": True,
    }


def test_cache_hit_sends_no_request() -> None:
    starter = Starter([resolved(["f1"])])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",)], create=False)
    assert client.resolve_folders([("A",)], create=False) == ["f1"]
    assert len(starter.sent()) == 1


def test_mixed_paths_send_only_uncached_in_caller_order() -> None:
    starter = Starter([resolved(["fa"]), resolved(["fc", "fb"])])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",)], create=False)
    result = client.resolve_folders([("C",), ("A",), ("B",)], create=False)
    assert result == ["fc", "fa", "fb"]
    assert starter.sent()[1]["params"]["paths"] == [["C"], ["B"]]


def test_null_and_error_entries_are_not_cached() -> None:
    starter = Starter([resolved([None, {"error": "x"}]), resolved(["f1", "f2"])])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",), ("B",)], create=False)
    assert client.resolve_folders([("A",), ("B",)], create=False) == ["f1", "f2"]
    assert starter.sent()[1]["params"]["paths"] == [["A"], ["B"]]


def test_cache_survives_a_restart() -> None:
    starter = Starter([resolved(["f1"]), BridgeError("EOF")], [ok([])])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",)], create=False)
    with pytest.raises(BridgeError, match="EOF"):
        client.list_new("f1", None)
    assert client.resolve_folders([("A",)], create=False) == ["f1"]
    assert client.list_new("f1", None) == []
    assert starter.starts == 2
    assert starter.sent(1)[0]["params"]["store_id"] == "S"


def test_failed_resolve_keeps_nothing_cached() -> None:
    starter = Starter([err(-32603, "boom")], [resolved(["f1"])])
    client = BridgeClient(starter, "Store")
    with pytest.raises(BridgeError, match="boom"):
        client.resolve_folders([("A",)], create=False)
    assert client.resolve_folders([("A",)], create=False) == ["f1"]


def test_list_new_params_and_lazy_store_id() -> None:
    rows = [{"entry_id": "e1"}]
    starter = Starter([ok({"store_id": "S", "folder_ids": []}), ok(rows), ok(rows)])
    client = BridgeClient(starter, "Store")
    assert client.list_new("f1", "2026-01-01T00:00:00Z") == rows
    client.list_new("f1", None)
    sent = starter.sent()
    assert sent[0]["method"] == "resolve_folders"
    assert sent[0]["params"] == {"store": "Store", "paths": [], "create": False}
    assert sent[1]["params"] == {
        "store_id": "S",
        "folder_id": "f1",
        "since": "2026-01-01T00:00:00Z",
    }
    assert sent[2]["params"]["since"] is None
    assert sent[1]["method"] == sent[2]["method"] == "list_new"
    assert len(sent) == 3


def test_store_id_comes_from_resolve_folders_reply() -> None:
    starter = Starter([resolved(["f1"]), ok({"e1": {"error": "x"}, "e2": {"error": "y"}})])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",)], create=False)
    assert client.get_details(["e1", "e2"]) == {"e1": {"error": "x"}, "e2": {"error": "y"}}
    sent = starter.sent()
    assert [s["method"] for s in sent] == ["resolve_folders", "get_details"]
    assert sent[1]["params"] == {"store_id": "S", "entry_ids": ["e1", "e2"]}


def test_move_params_and_result() -> None:
    moves: list[MoveEntry] = [{"entry_id": "e1", "folder_id": "f1"}]
    starter = Starter([resolved([]), ok({"e1": "ok"})])
    client = BridgeClient(starter, "Store")
    assert client.move(moves) == {"e1": "ok"}
    assert starter.sent()[1]["params"] == {"store_id": "S", "moves": moves}
    assert starter.sent()[1]["method"] == "move"


def test_move_error_drops_that_folder_from_cache() -> None:
    moves: list[MoveEntry] = [
        {"entry_id": "e1", "folder_id": "f1"},
        {"entry_id": "e2", "folder_id": "f2"},
    ]
    starter = Starter(
        [resolved(["f1", "f2"]), ok({"e1": {"error": "gone"}, "e2": "ok"}), resolved(["f1b"])]
    )
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",), ("B",)], create=True)
    assert client.move(moves)["e1"] == {"error": "gone"}
    assert client.resolve_folders([("A",), ("B",)], create=True) == ["f1b", "f2"]
    assert starter.sent()[2]["params"]["paths"] == [["A"]]


def test_get_details_reply_missing_an_entry_is_an_error() -> None:
    client = BridgeClient(Starter([resolved([]), ok({"e1": {"error": "x"}})]), "Store")
    with pytest.raises(BridgeError, match=r"lacks entries \['e2'\]"):
        client.get_details(["e1", "e2"])


def test_move_reply_missing_an_outcome_is_an_error_and_forgets_its_folder() -> None:
    moves: list[MoveEntry] = [
        {"entry_id": "e1", "folder_id": "f1"},
        {"entry_id": "e2", "folder_id": "f2"},
    ]
    starter = Starter([resolved(["f1", "f2"]), ok({"e1": "ok"}), resolved(["f2b"])])
    client = BridgeClient(starter, "Store")
    client.resolve_folders([("A",), ("B",)], create=True)
    with pytest.raises(BridgeError, match=r"outcomes for \['e2'\]"):
        client.move(moves)
    assert client.resolve_folders([("A",), ("B",)], create=True) == ["f1", "f2b"]


def test_close_closes_live_transport_and_noop_when_never_started() -> None:
    starter = Starter([ok({"pong": True})])
    client = BridgeClient(starter, "Store")
    client.close()
    assert starter.starts == 0
    client.ping()
    client.close()
    assert starter.transports[0].closed


def test_bridge_client_satisfies_bridge_protocol() -> None:
    bridge: Bridge = BridgeClient(Starter(), "Store")
    assert bridge is not None
