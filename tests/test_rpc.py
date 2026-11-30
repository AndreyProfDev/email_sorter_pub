import json

import pytest
from fake_transport import FakeTransport, Responder, err, ok, raw, stale

from email_sorter.bridge.rpc import RpcSession
from email_sorter.bridge.transport import Transport
from email_sorter.errors import BridgeError, ConfigError, OutlookUnavailable


class Starter:
    """Hands out one fake transport per start, in order."""

    def __init__(self, *scripts: list[Responder | BridgeError]) -> None:
        self.transports = [FakeTransport(script) for script in scripts]
        self.starts = 0

    def __call__(self) -> Transport:
        self.starts += 1
        return self.transports[self.starts - 1]


def test_call_returns_result_and_sends_request() -> None:
    starter = Starter([ok({"pong": True})])
    session = RpcSession(starter)
    assert session.call("ping") == {"pong": True}
    sent = json.loads(starter.transports[0].written[0])
    assert sent["method"] == "ping"
    assert sent["jsonrpc"] == "2.0"
    assert "params" not in sent


def test_call_sends_params() -> None:
    starter = Starter([ok(1)])
    RpcSession(starter).call("m", {"a": [1]})
    assert json.loads(starter.transports[0].written[0])["params"] == {"a": [1]}


def test_transport_is_started_once_while_healthy() -> None:
    starter = Starter([ok(1), ok(2)])
    session = RpcSession(starter)
    assert [session.call("a"), session.call("b")] == [1, 2]
    assert starter.starts == 1
    assert not starter.transports[0].killed


@pytest.mark.parametrize(
    ("step", "message"),
    [
        (raw(b"not json"), "malformed reply"),
        (raw(b'{"jsonrpc": "2.0"}'), "malformed reply"),
        (
            raw(b'[{"jsonrpc": "2.0", "id": 1, "result": 1}]'),
            r"^malformed reply: not a single response$",
        ),
        (stale(1), "does not match request id"),
        (BridgeError("timeout"), "timeout"),
        (err(-32601, "no such method"), "bridge error -32601: no such method"),
    ],
)
def test_failure_kills_and_next_call_restarts(step: Responder | BridgeError, message: str) -> None:
    starter = Starter([step], [ok("again")])
    session = RpcSession(starter)
    with pytest.raises(BridgeError, match=message):
        session.call("m")
    assert starter.transports[0].killed
    assert session.call("m") == "again"
    assert starter.starts == 2


@pytest.mark.parametrize("code", [-32001, -32002])
def test_outlook_unavailable_keeps_the_bridge(code: int) -> None:
    starter = Starter([err(code, "outlook gone"), ok("back")])
    session = RpcSession(starter)
    with pytest.raises(OutlookUnavailable, match="outlook gone"):
        session.call("m")
    assert not starter.transports[0].killed
    assert session.call("m") == "back"
    assert starter.starts == 1


def test_unknown_store_is_a_config_error_and_keeps_the_bridge() -> None:
    starter = Starter([err(-32004, "unknown store 'Work'", ["Home", "Archive"])])
    with pytest.raises(ConfigError, match=r"unknown store 'Work': \['Home', 'Archive'\]"):
        RpcSession(starter).call("m")
    assert not starter.transports[0].killed


def test_close_without_start_starts_nothing() -> None:
    starter = Starter()
    RpcSession(starter).close()
    assert starter.starts == 0


def test_close_after_kill_starts_nothing() -> None:
    starter = Starter([BridgeError("EOF")])
    session = RpcSession(starter)
    with pytest.raises(BridgeError, match="EOF"):
        session.call("m")
    session.close()
    assert starter.starts == 1
    assert not starter.transports[0].closed


def test_close_closes_live_transport_once() -> None:
    starter = Starter([ok(1)])
    session = RpcSession(starter)
    session.call("m")
    session.close()
    assert starter.transports[0].closed
    assert not starter.transports[0].killed
    starter.transports[0].closed = False
    session.close()
    assert not starter.transports[0].closed
