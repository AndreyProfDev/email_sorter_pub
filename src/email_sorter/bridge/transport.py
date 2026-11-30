"""Line transport to the Outlook bridge process."""

import contextlib
import os
import selectors
import subprocess
import time
from typing import IO, Protocol

from email_sorter.errors import BridgeError, ConfigError

READ_CHUNK = 65536


class Transport(Protocol):
    """One live bridge process, spoken to a line at a time."""

    def write_line(self, line: bytes) -> None:
        """Send `line` plus a newline; raise `BridgeError` if the bridge is gone."""
        ...

    def read_line(self) -> bytes:
        """Return the next reply line without its newline; `BridgeError` on deadline or EOF."""
        ...

    def kill(self) -> None:
        """Kill the bridge and wait for it."""
        ...

    def close(self) -> None:
        """Ask the bridge to stop by closing its stdin; kill it if it does not."""
        ...


def require_pipe(stream: IO[bytes] | None) -> IO[bytes]:
    """The pipe of a started process; `Popen` types it as optional."""
    if stream is None:
        msg = "bridge process has no pipe"
        raise BridgeError(msg)
    return stream


class PopenTransport:
    """A bridge started with `subprocess.Popen`, read under a per-line deadline."""

    def __init__(self, command: list[str], cwd: str, timeout_s: float) -> None:
        """Start `command` in `cwd`; a start failure is a `ConfigError`."""
        try:
            self._proc = subprocess.Popen(  # noqa: S603 - argv is the owner's config, no shell
                command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
        except OSError as err:
            msg = f"bridge_command {command} failed to start: {err}"
            raise ConfigError(msg) from err
        self._stdin = require_pipe(self._proc.stdin)
        self._stdout = require_pipe(self._proc.stdout)
        self._selector = selectors.DefaultSelector()
        self._selector.register(self._stdout, selectors.EVENT_READ)
        self._buffer = b""
        self._timeout_s = timeout_s

    def write_line(self, line: bytes) -> None:
        """Send `line` plus a newline; raise `BridgeError` if the bridge is gone."""
        try:
            self._stdin.write(line + b"\n")
            self._stdin.flush()
        except BrokenPipeError as err:
            msg = "broken pipe"
            raise BridgeError(msg) from err

    def read_line(self) -> bytes:
        """Return the next reply line without its newline, within one deadline."""
        deadline = time.monotonic() + self._timeout_s
        while b"\n" not in self._buffer:
            if not self._selector.select(deadline - time.monotonic()):
                msg = "timeout"
                raise BridgeError(msg)
            chunk = os.read(self._stdout.fileno(), READ_CHUNK)
            if not chunk:
                msg = "EOF"
                raise BridgeError(msg)
            self._buffer += chunk
        line, _, self._buffer = self._buffer.partition(b"\n")
        return line

    def kill(self) -> None:
        """Kill the bridge, wait for it and release its pipes."""
        self._proc.kill()
        self._proc.wait()
        self._release()

    def close(self) -> None:
        """Close the bridge's stdin and wait for it to exit; kill it after the timeout."""
        self._stdin.close()
        try:
            self._proc.wait(timeout=self._timeout_s)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        self._release()

    def _release(self) -> None:
        # A failed write leaves unflushed bytes, so closing stdin can raise BrokenPipeError.
        with contextlib.suppress(BrokenPipeError):
            self._stdin.close()
        self._stdout.close()
        self._selector.close()
