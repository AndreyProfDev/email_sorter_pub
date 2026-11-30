"""JSON-RPC session over a restartable bridge transport."""

import json
from collections.abc import Callable, Mapping
from typing import Any

from jsonrpcclient import Error, Ok, parse_json, request
from jsonrpcclient.responses import InvalidResponse

from email_sorter.bridge.transport import Transport
from email_sorter.errors import BridgeError, ConfigError, OutlookUnavailable

OUTLOOK_UNAVAILABLE_CODES = (-32001, -32002)
UNKNOWN_STORE_CODE = -32004


class RpcSession:
    """One request at a time; a broken exchange kills the bridge, the next call restarts it."""

    def __init__(self, start_transport: Callable[[], Transport]) -> None:
        """Remember how to start a bridge; none is started until the first call."""
        self._start_transport = start_transport
        self._transport: Transport | None = None

    def call(self, method: str, params: Mapping[str, object] | None = None) -> Any:  # noqa: ANN401 - result shapes are trusted
        """Send one request and return its `result`; `BridgeError` if the exchange broke."""
        if self._transport is None:
            self._transport = self._start_transport()
        transport = self._transport
        try:
            return self._exchange(transport, method, params)
        except BridgeError:
            self._kill(transport)
            raise
        except (InvalidResponse, ValueError) as err:
            self._kill(transport)
            msg = f"malformed reply: {err}"
            raise BridgeError(msg) from err

    def close(self) -> None:
        """Stop the live bridge; with none live, do nothing."""
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    def _kill(self, transport: Transport) -> None:
        transport.kill()
        self._transport = None

    def _exchange(
        self, transport: Transport, method: str, params: Mapping[str, object] | None
    ) -> Any:  # noqa: ANN401 - result shapes are trusted
        req = request(method, dict(params) if params else None)
        transport.write_line(json.dumps(req).encode())
        reply = parse_json(transport.read_line())
        if not isinstance(reply, Ok | Error):
            msg = "malformed reply: not a single response"
            raise BridgeError(msg)
        if reply.id != req["id"]:
            msg = f"reply id {reply.id!r} does not match request id {req['id']!r}"
            raise BridgeError(msg)
        if isinstance(reply, Ok):
            return reply.result
        if reply.code in OUTLOOK_UNAVAILABLE_CODES:
            raise OutlookUnavailable(reply.message)
        if reply.code == UNKNOWN_STORE_CODE:
            msg = f"{reply.message}: {reply.data}"
            raise ConfigError(msg)
        msg = f"bridge error {reply.code}: {reply.message}"
        raise BridgeError(msg)
