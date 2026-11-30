import json
import sys
from pathlib import Path

import pytest

from email_sorter.bridge.transport import PopenTransport, Transport, require_pipe
from email_sorter.errors import BridgeError, ConfigError

FAKE = str(Path(__file__).parent / "fake_bridge.py")
REQUEST = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode()


def start(mode: str, cwd: Path, timeout_s: float = 5.0) -> PopenTransport:
    return PopenTransport([sys.executable, "-u", FAKE, mode], str(cwd), timeout_s)


def round_trip(transport: Transport) -> object:
    transport.write_line(REQUEST)
    return json.loads(transport.read_line())["result"]


def test_ping_round_trip_twice_then_clean_close(tmp_path: Path) -> None:
    transport = start("ping", tmp_path)
    assert round_trip(transport) == {"pong": True}
    assert round_trip(transport) == {"pong": True}
    transport.close()
    assert transport._proc.returncode == 0
    assert transport._stdout.closed
    assert transport._stdin.closed
    assert transport._selector.get_map() is None


def test_reply_split_across_two_writes(tmp_path: Path) -> None:
    transport = start("split", tmp_path)
    assert round_trip(transport) == {"pong": True}
    transport.kill()


def test_crlf_reply_keeps_the_carriage_return(tmp_path: Path) -> None:
    transport = start("crlf", tmp_path)
    transport.write_line(REQUEST)
    line = transport.read_line()
    assert line.endswith(b"}\r")
    assert json.loads(line)["result"] == {"pong": True}
    transport.kill()


def test_late_reply_times_out(tmp_path: Path) -> None:
    transport = start("late", tmp_path, timeout_s=0.2)
    transport.write_line(REQUEST)
    with pytest.raises(BridgeError, match=r"^timeout$"):
        transport.read_line()
    transport.kill()
    assert transport._proc.returncode is not None


def test_eof_before_reply(tmp_path: Path) -> None:
    transport = start("eof", tmp_path)
    transport.write_line(REQUEST)
    with pytest.raises(BridgeError, match=r"^EOF$"):
        transport.read_line()
    transport.kill()


def test_write_after_bridge_exited_is_a_bridge_error(tmp_path: Path) -> None:
    transport = start("exit-after-first", tmp_path)
    assert round_trip(transport) == {"pong": True}
    transport._proc.wait()
    with pytest.raises(BridgeError, match=r"^broken pipe$"):
        transport.write_line(REQUEST)
    transport.kill()
    assert transport._stdin.closed


def test_a_process_without_a_pipe_is_a_bridge_error() -> None:
    with pytest.raises(BridgeError, match=r"^bridge process has no pipe$"):
        require_pipe(None)


def test_missing_command_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"bridge_command \['/nonexistent'\] failed to start"):
        PopenTransport(["/nonexistent"], str(tmp_path), 1.0)


def test_close_kills_a_bridge_that_ignores_eof(tmp_path: Path) -> None:
    transport = start("ignore-eof", tmp_path, timeout_s=0.2)
    transport.close()
    assert transport._proc.returncode is not None
    assert transport._proc.returncode != 0
    assert transport._stdout.closed


def test_bridge_runs_in_the_given_directory(tmp_path: Path) -> None:
    transport = start("cwd", tmp_path)
    assert Path(str(round_trip(transport))).resolve() == tmp_path.resolve()
    transport.close()


def test_buffered_lines_are_returned_first_line_first(tmp_path: Path) -> None:
    transport = start("ping", tmp_path)
    transport._buffer = b"one\ntwo\nthree"
    assert transport.read_line() == b"one"
    assert transport._buffer == b"two\nthree"
    assert transport.read_line() == b"two"
    assert transport._buffer == b"three"
    transport.kill()


def test_two_replies_in_one_chunk_are_read_one_at_a_time(tmp_path: Path) -> None:
    transport = start("ping", tmp_path)
    transport.write_line(REQUEST)
    transport.write_line(REQUEST)
    first = transport.read_line()
    second = transport.read_line()
    assert json.loads(first)["id"] == json.loads(second)["id"] == 1
    transport.close()
