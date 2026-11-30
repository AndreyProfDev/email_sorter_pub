import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from cli_helpers import errors, write_config, write_rules
from fake_mailbox import FakeBridge
from fake_transport import FakeTransport, ok

from email_sorter.cli import _connect, _utc_now, main
from email_sorter.config import Config
from email_sorter.errors import BridgeError


class FakeClient(FakeBridge):
    """A bridge that also pings and records its close."""

    def __init__(self) -> None:
        super().__init__([], {}, {("Inbox",): "src"})
        self.ping_error: BridgeError | None = None
        self.closed = False

    def ping(self) -> dict[str, Any]:
        if self.ping_error is not None:
            raise self.ping_error
        return {"pong": True}

    def close(self) -> None:
        self.closed = True


class StopLoopError(Exception):
    pass


def test_ping_closes_the_client(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client = FakeClient()
    assert main(["ping", "--config", str(write_config(tmp_path))], connect=lambda _: client) == 0
    assert capsys.readouterr().out == '{"pong": true}\n'
    assert client.closed


def test_failed_ping_closes_the_client_and_logs_the_error(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client = FakeClient()
    client.ping_error = BridgeError("down")
    assert main(["ping", "--config", str(write_config(tmp_path))], connect=lambda _: client) == 1
    assert errors(caplog) == ["ping failed: down"]
    assert client.closed


def test_run_once_polls_once_at_the_given_time_and_closes_the_client(tmp_path: Path) -> None:
    write_rules(tmp_path)
    client = FakeClient()
    now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def no_sleep(_seconds: float) -> None:
        raise StopLoopError

    config = write_config(tmp_path, first_run="now")
    code = main(
        ["run", "--once", "--config", str(config)],
        connect=lambda _: client,
        sleep=no_sleep,
        now=lambda: now,
    )
    assert code == 0
    assert client.list_new_calls == [("src", "2026-01-01T08:59:00Z")]
    assert client.closed


def test_run_sleeps_the_poll_interval_between_polls(tmp_path: Path) -> None:
    write_rules(tmp_path)
    client = FakeClient()
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise StopLoopError

    config = write_config(tmp_path, poll_interval_s=5)
    with pytest.raises(StopLoopError):
        main(["run", "--config", str(config)], connect=lambda _: client, sleep=sleep)
    assert sleeps == [5, 5]
    assert len(client.list_new_calls) == 2
    assert client.closed


def test_missing_nested_source_folder_returns_one_with_its_whole_path(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_rules(tmp_path)
    client = FakeClient()
    config = write_config(tmp_path, source_folder="Inbox/Sub")
    assert main(["run", "--once", "--config", str(config)], connect=lambda _: client) == 1
    assert errors(caplog) == ["source folder Inbox/Sub not found in store S"]
    assert client.closed


class FakeServer:
    def __init__(self) -> None:
        self.served = 0

    def serve_forever(self) -> None:
        self.served += 1


def never_connect(_cfg: Config) -> FakeClient:
    raise AssertionError


def test_ui_without_a_rules_file_logs_one_error_and_makes_no_server(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def make_server(*_args: object) -> FakeServer:
        raise AssertionError

    config = write_config(tmp_path, rules_file=None)
    argv = ["ui", "--config", str(config), "--static-dir", str(tmp_path)]
    assert main(argv, make_server=make_server) == 1
    [line] = errors(caplog)
    assert "rules_file" in line


@pytest.mark.parametrize(
    ("flags", "host", "port"),
    [([], "127.0.0.1", 8765), (["--host", "0.0.0.0", "--port", "0"], "0.0.0.0", 0)],
)
def test_ui_serves_the_rules_file_without_a_bridge(
    tmp_path: Path, flags: list[str], host: str, port: int
) -> None:
    server = FakeServer()
    calls: list[tuple[Path, Path, str, int]] = []

    def make_server(rules_file: Path, static_dir: Path, host: str, port: int) -> FakeServer:
        calls.append((rules_file, static_dir, host, port))
        return server

    config = write_config(tmp_path)
    argv = ["ui", "--config", str(config), "--static-dir", str(tmp_path / "s"), *flags]
    assert main(argv, make_server=make_server, connect=never_connect) == 0
    assert calls == [(tmp_path / "rules.yaml", tmp_path / "s", host, port)]
    assert server.served == 1


def test_ui_loads_the_real_server_and_refuses_a_dir_without_index_html(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "empty").mkdir()
    argv = ["ui", "--config", str(write_config(tmp_path)), "--static-dir", str(tmp_path / "empty")]
    assert main(argv, connect=never_connect) == 1
    [line] = errors(caplog)
    assert "no index.html" in line


def test_utc_now_is_the_current_time_in_utc() -> None:
    before = datetime.now(UTC)
    got = _utc_now()
    assert got.tzinfo is UTC
    assert before <= got <= datetime.now(UTC)


def test_connect_starts_the_configured_bridge_on_first_use() -> None:
    started: list[tuple[list[str], str, float]] = []
    transport = FakeTransport([ok({"store_id": "id", "folder_ids": ["f"]})])

    def start(command: list[str], cwd: str, timeout_s: float) -> FakeTransport:
        started.append((command, cwd, timeout_s))
        return transport

    cfg = Config.model_validate(
        {
            "store": "S",
            "source_folder": "Inbox",
            "target_root": "",
            "rules_file": "r.yaml",
            "state_file": "s.json",
            "first_run": "now",
            "bridge_command": ["b", "-x"],
            "bridge_cwd": "/b",
            "bridge_timeout_s": 4,
        }
    )
    client = _connect(cfg, start)
    assert started == []
    assert client.resolve_folders([("Inbox",)], create=False) == ["f"]
    assert started == [(["b", "-x"], "/b", 4.0)]
    assert json.loads(transport.written[0])["params"]["store"] == "S"
