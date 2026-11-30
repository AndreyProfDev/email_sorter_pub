"""In-memory `Transport` that answers each request from a script."""

import json
from collections.abc import Callable
from typing import Any

from email_sorter.errors import BridgeError

Responder = Callable[[dict[str, Any]], bytes]


def ok(result: object) -> Responder:
    """Reply with `result` under the request's id."""
    return lambda req: json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()


def err(code: int, message: str, data: object = None) -> Responder:
    """Reply with an error object under the request's id."""
    error: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        error["data"] = data
    return lambda req: json.dumps({"jsonrpc": "2.0", "id": req["id"], "error": error}).encode()


def stale(result: object) -> Responder:
    """Reply with `result` under an id that is not the request's."""
    return lambda req: json.dumps(
        {"jsonrpc": "2.0", "id": req["id"] + 1000, "result": result}
    ).encode()


def raw(line: bytes) -> Responder:
    """Reply with `line` as it is."""
    return lambda _req: line


class FakeTransport:
    """Pops one script entry per `read_line`: a responder answers, an error is raised."""

    def __init__(self, script: list[Responder | BridgeError]) -> None:
        """Hold the script and start with nothing written."""
        self._script = list(script)
        self.written: list[bytes] = []
        self.killed = False
        self.closed = False

    def write_line(self, line: bytes) -> None:
        """Record the request line."""
        self.written.append(line)

    def read_line(self) -> bytes:
        """Answer the last written request from the next script entry."""
        step = self._script.pop(0)
        if isinstance(step, BridgeError):
            raise step
        return step(json.loads(self.written[-1]))

    def kill(self) -> None:
        """Record the kill."""
        self.killed = True

    def close(self) -> None:
        """Record the close."""
        self.closed = True
