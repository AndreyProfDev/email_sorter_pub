"""`serve` over in-memory pipes with a fake attach."""

import io
import json
from typing import Any, override

from fake_outlook import (
    FakeComError,
    FakeFolder,
    FakeItem,
    FakeNamespace,
    FakeStore,
    FakeTable,
    FakeTableFolder,
)

from email_sorter.bridge_server.server import serve


class _Attacher:
    """An `attach` that hands out one namespace, or raises when told to."""

    def __init__(self, namespace: Any, error: Exception | None = None) -> None:
        self.namespace = namespace
        self.error = error
        self.calls = 0

    def __call__(self) -> Any:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.namespace


class _CountingStdout(io.StringIO):
    def __init__(self) -> None:
        super().__init__()
        self.flushes = 0

    @override
    def flush(self) -> None:
        self.flushes += 1
        super().flush()


def _namespace() -> FakeNamespace:
    ns = FakeNamespace([FakeStore("Work", "sid-work")])
    ns.folders["f", "s"] = FakeTableFolder(FakeTable([]))
    ns.items["e1", "s"] = FakeItem(body="hello")
    return ns


def _request(request_id: object, method: str, **params: object) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})


def _serve(*lines: str, attach: _Attacher | None = None) -> tuple[list[dict[str, Any]], _Attacher]:
    attacher = attach or _Attacher(_namespace())
    stdout = _CountingStdout()
    serve(
        io.StringIO("".join(f"{line}\n" for line in lines)),
        stdout,
        attach=attacher,
        com_error=FakeComError,
    )
    assert stdout.flushes == len(lines)
    assert stdout.getvalue().count("\n") == len(lines)
    return [json.loads(line) for line in stdout.getvalue().splitlines()], attacher


def _error(request_id: object, code: int, message: str, data: object = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def test_eof_returns_with_no_output() -> None:
    replies, attacher = _serve()
    assert replies == []
    assert attacher.calls == 0


def test_ping_never_attaches() -> None:
    replies, attacher = _serve(
        _request(1, "ping"),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
        attach=_Attacher(None, RuntimeError("must not attach")),
    )
    assert replies == [
        {"jsonrpc": "2.0", "id": 1, "result": {"pong": True}},
        {"jsonrpc": "2.0", "id": 2, "result": {"pong": True}},
    ]
    assert attacher.calls == 0


def test_bad_params_answer_32602_without_attaching() -> None:
    lines = (
        _request(1, "list_new", store_id="s", folder_id="f"),
        _request(2, "list_new", store_id="s", folder_id="f", since=None, extra=1),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "list_new", "params": [1]}),
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "list_new"}),
        _request(5, "ping", x=1),
        json.dumps({"jsonrpc": "2.0", "id": 6, "method": "ping", "params": None}),
    )
    replies, attacher = _serve(*lines)
    keys = ["folder_id", "since", "store_id"]
    message = f"params must be an object with exactly the keys {keys}"
    assert replies == [
        _error(1, -32602, message),
        _error(2, -32602, message),
        _error(3, -32602, message),
        _error(4, -32602, message),
        _error(5, -32602, "params must be an object with exactly the keys []"),
        _error(6, -32602, "params must be an object with exactly the keys []"),
    ]
    assert attacher.calls == 0


def test_unknown_method() -> None:
    replies, attacher = _serve(
        _request(1, "nope"),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": 7}),
    )
    assert replies == [
        _error(1, -32601, "unknown method 'nope'"),
        _error(2, -32601, "unknown method 7"),
    ]
    assert attacher.calls == 0


def test_attach_com_error_answers_32001_and_next_request_attaches_again() -> None:
    attacher = _Attacher(None, FakeComError("no outlook"))
    replies, _ = _serve(
        _request(1, "get_details", store_id="s", entry_ids=[]),
        _request(2, "get_details", store_id="s", entry_ids=[]),
        attach=attacher,
    )
    assert replies == [
        _error(1, -32001, "Outlook not running", "no outlook"),
        _error(2, -32001, "Outlook not running", "no outlook"),
    ]
    assert attacher.calls == 2


def test_namespace_is_cached_across_ops() -> None:
    replies, attacher = _serve(
        _request(1, "get_details", store_id="s", entry_ids=["e1"]),
        _request(2, "get_details", store_id="s", entry_ids=["e1"]),
    )
    details: dict[str, Any] = {"e1": {"recipients": [], "body": "hello"}}
    assert replies == [
        {"jsonrpc": "2.0", "id": 1, "result": details},
        {"jsonrpc": "2.0", "id": 2, "result": details},
    ]
    assert attacher.calls == 1


def test_com_error_escaping_an_op_answers_32002_and_reattaches() -> None:
    replies, attacher = _serve(
        _request(1, "list_new", store_id="s", folder_id="missing", since=None),
        _request(2, "get_details", store_id="s", entry_ids=["e1"]),
    )
    assert replies == [
        _error(1, -32002, "no folder missing"),
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"e1": {"recipients": [], "body": "hello"}},
        },
    ]
    assert attacher.calls == 2


def test_per_item_error_keeps_the_namespace() -> None:
    replies, attacher = _serve(
        _request(1, "get_details", store_id="s", entry_ids=["gone"]),
        _request(2, "get_details", store_id="s", entry_ids=["e1"]),
    )
    assert replies[0]["result"] == {"gone": {"error": "item gone gone"}}
    assert replies[1]["result"] == {"e1": {"recipients": [], "body": "hello"}}
    assert attacher.calls == 1


def test_folders_add_failure_is_a_path_error_and_keeps_the_namespace() -> None:
    root = FakeFolder("root", "r", add_errors={"Bad": "refused"})
    ns = FakeNamespace([FakeStore("Work", "sid-work", root)])
    resolve = _request(1, "resolve_folders", store="Work", paths=[["Bad"], ["Ok"]], create=True)
    replies, attacher = _serve(
        resolve,
        _request(2, "get_details", store_id="s", entry_ids=[]),
        attach=_Attacher(ns),
    )
    assert replies[0]["result"] == {
        "store_id": "sid-work",
        "folder_ids": [{"error": "refused"}, "id-new-Ok"],
    }
    assert replies[1]["result"] == {}
    assert attacher.calls == 1


def test_op_error_carries_code_message_and_data() -> None:
    replies, _ = _serve(
        _request(7, "resolve_folders", store="Nope", paths=[], create=False),
    )
    assert replies == [_error(7, -32004, "unknown store 'Nope'", ["Work"])]


def test_other_exception_answers_32603_and_keeps_the_namespace() -> None:
    replies, attacher = _serve(
        _request(1, "list_new", store_id="s", folder_id="f", since="garbage"),
        _request(2, "get_details", store_id="s", entry_ids=["e1"]),
    )
    assert replies[0] == _error(1, -32603, "Internal error: Invalid isoformat string: 'garbage'")
    assert replies[1]["result"] == {"e1": {"recipients": [], "body": "hello"}}
    assert attacher.calls == 1


def test_garbage_line_answers_32603_with_null_id() -> None:
    replies, attacher = _serve("not json", "[1]")
    assert replies[0]["id"] is None
    assert replies[0]["error"]["code"] == -32603
    assert replies[0]["error"]["message"].startswith("Internal error: ")
    assert replies[1] == _error(None, -32603, "Internal error: request is not an object")
    assert attacher.calls == 0


def test_non_ascii_subject_travels_as_ascii() -> None:
    ns = _namespace()
    ns.items["café", "s"] = FakeItem(body="naïve")
    stdout = io.StringIO()
    serve(
        io.StringIO(_request(1, "get_details", store_id="s", entry_ids=["café"]) + "\n"),
        stdout,
        attach=_Attacher(ns),
        com_error=FakeComError,
    )
    assert stdout.getvalue().isascii()
    assert json.loads(stdout.getvalue())["result"] == {"café": {"recipients": [], "body": "naïve"}}
