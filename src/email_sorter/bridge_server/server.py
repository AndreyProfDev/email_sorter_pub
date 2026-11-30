"""JSON-RPC loop of the bridge: one request line in, one reply line out."""

import json
from collections.abc import Callable, Mapping
from typing import Any, TextIO

from email_sorter.bridge_protocol import PingParams
from email_sorter.bridge_server.ops import OPS, OpContext, OpError


def _error(request_id: object, code: int, message: str, data: object = None) -> dict[str, object]:
    error: dict[str, object] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": error}


def _parse(line: str) -> dict[str, Any]:
    loaded: Any = json.loads(line)
    checked: object = loaded
    if not isinstance(checked, dict):
        message = "request is not an object"
        raise TypeError(message)
    request: dict[str, Any] = loaded
    return request


def _check_params(params: Any, required: frozenset[str]) -> Mapping[str, object]:  # noqa: ANN401
    checked: object = params
    if not isinstance(checked, dict) or checked.keys() != required:
        message = f"params must be an object with exactly the keys {sorted(required)}"
        raise OpError(-32602, message, None)
    typed: Mapping[str, object] = params
    return typed


class _Session:
    """The request handler; it keeps the Outlook namespace between requests."""

    def __init__(self, attach: Callable[[], Any], com_error: type[Exception]) -> None:
        self._attach = attach
        self._com_error = com_error
        self._namespace: Any = None

    def handle(self, line: str) -> dict[str, object]:
        """Answer one request line with a reply object; never raises."""
        request_id = None
        try:
            request = _parse(line)
            request_id = request.get("id")
            result = self._dispatch(request)
        except OpError as exc:
            return _error(request_id, exc.code, exc.message, exc.data)
        except self._com_error as exc:
            # A COM call failed mid-op: Outlook may have restarted, so attach again next time.
            self._namespace = None
            return _error(request_id, -32002, str(exc))
        except Exception as exc:  # The loop must survive any failure; the namespace is kept.
            return _error(request_id, -32603, f"Internal error: {exc}")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, request: Mapping[str, Any]) -> object:
        method = request.get("method")
        params = request.get("params", {})
        if method == "ping":
            _check_params(params, PingParams.__required_keys__)
            return {"pong": True}
        if not isinstance(method, str) or method not in OPS:
            message = f"unknown method {method!r}"
            raise OpError(-32601, message, None)
        required, op = OPS[method]
        checked = _check_params(params, required)
        return op(OpContext(self._attached(), self._com_error), checked)

    def _attached(self) -> Any:  # noqa: ANN401
        if self._namespace is None:
            try:
                self._namespace = self._attach()
            except self._com_error as exc:
                raise OpError(-32001, "Outlook not running", str(exc)) from exc
        return self._namespace


def serve(
    stdin: TextIO,
    stdout: TextIO,
    *,
    attach: Callable[[], Any],
    com_error: type[Exception],
) -> None:
    """Answer each request line on `stdout` until `stdin` ends."""
    session = _Session(attach, com_error)
    for line in stdin:
        stdout.write(json.dumps(session.handle(line)) + "\n")
        stdout.flush()
