"""Command line entry point of email-sorter: the poll loop, `ping` and the rules editor."""

import argparse
import importlib
import json
import logging
import sys
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Protocol

from email_sorter.bridge.client import Bridge, BridgeClient
from email_sorter.bridge.transport import PopenTransport, Transport
from email_sorter.config import Config, load_config
from email_sorter.errors import BridgeError, ConfigError, OutlookUnavailable
from email_sorter.poll import poll_once
from email_sorter.rules import file_version, load_rules
from email_sorter.rules.model import Rule
from email_sorter.state import first_run_state, load_state, save_state

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Send INFO and above to stderr with a timestamp, so the container log shows each poll."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _resolve_source(bridge: Bridge, cfg: Config) -> str:
    """Return the source folder's id; a missing folder is a config error."""
    entry = bridge.resolve_folders([cfg.source_folder], create=False)[0]
    if isinstance(entry, str):
        return entry
    if entry is None:
        msg = f"source folder {'/'.join(cfg.source_folder)} not found in store {cfg.store}"
        raise ConfigError(msg)
    raise BridgeError(entry["error"])


def _version(path: Path) -> str | None:
    """Return the version of the rules file, or None if it cannot be read."""
    try:
        return file_version(path.read_bytes())
    except OSError:
        return None


def _reload(
    path: Path, version: str | None, rules: tuple[Rule, ...]
) -> tuple[str | None, tuple[Rule, ...]]:
    """Return the rules file's version and rules, reloaded when its content changed.

    A file that cannot be read or loaded is logged once and the previous rules stay in use.
    """
    current = _version(path)
    if current == version:
        return version, rules
    if current is None:
        logger.error("rules file unreadable: %s; keeping the previous rules", path)
        return current, rules
    try:
        loaded = load_rules(path)
    except ConfigError as err:
        # One line, no traceback, is the contract.
        logger.error("%s; keeping the previous rules", err)  # noqa: TRY400
        return current, rules
    logger.info("rules reloaded: %d rules", len(loaded))
    return current, loaded


def run(
    cfg: Config,
    bridge: Bridge,
    *,
    max_polls: int | None,
    sleep: Callable[[float], None],
    now: Callable[[], datetime],
) -> None:
    """Sort the source folder every poll interval; return after `max_polls` polls, never if None.

    A bridge failure or Outlook being closed is logged and the next poll tries again. A changed
    rules file is reloaded before the next poll.
    """
    version = _version(cfg.rules_file)
    rules = load_rules(cfg.rules_file)
    state = load_state(cfg.state_file)
    if state is None:
        # Saved at once: a restart before the first poll must not start from a later time.
        state = first_run_state(cfg.first_run, now())
        save_state(cfg.state_file, state)
    source_id: str | None = None
    polls = 0
    while True:
        polls += 1
        version, rules = _reload(cfg.rules_file, version, rules)
        try:
            if source_id is None:
                source_id = _resolve_source(bridge, cfg)
            state = poll_once(bridge, rules, cfg, source_id, state, now)
        except (BridgeError, OutlookUnavailable) as err:
            logger.warning("poll failed: %s", err)
        if max_polls is not None and polls >= max_polls:
            return
        sleep(cfg.poll_interval_s)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="email-sorter")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="sort the source folder")
    run_parser.add_argument("--once", action="store_true", help="poll once and exit")
    ping_parser = commands.add_parser("ping", help="ask the bridge to answer")
    ui_parser = commands.add_parser("ui", help="serve the rules editor")
    ui_parser.add_argument("--host", default="127.0.0.1")
    ui_parser.add_argument("--port", type=int, default=8765)
    ui_parser.add_argument("--static-dir", type=Path, required=True)
    for sub in (run_parser, ping_parser, ui_parser):
        sub.add_argument("--config", type=Path, required=True)
    return parser


class Server(Protocol):
    """A server the `ui` command can run."""

    def serve_forever(self) -> None:
        """Serve requests until stopped."""
        ...


class Client(Bridge, Protocol):
    """A bridge the commands can use and must close."""

    def ping(self) -> dict[str, Any]:
        """Ask the bridge to answer."""
        ...

    def close(self) -> None:
        """Stop the live bridge."""
        ...


def _connect(
    cfg: Config, start: Callable[[list[str], str, float], Transport] = PopenTransport
) -> Client:
    """A client for the configured bridge; the bridge process starts on its first call."""
    return BridgeClient(
        partial(start, cfg.bridge_command, cfg.bridge_cwd, cfg.bridge_timeout_s), cfg.store
    )


def _serve_ui(
    cfg: Config,
    args: argparse.Namespace,
    make_server: Callable[[Path, Path, str, int], Server] | None,
) -> None:
    """Serve the rules editor; the `ui` package loads only here, not for `run` or `ping`."""
    make = make_server or importlib.import_module("email_sorter.ui.server").make_server
    make(cfg.rules_file, args.static_dir, args.host, args.port).serve_forever()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def main(
    argv: Sequence[str] | None = None,
    *,
    connect: Callable[[Config], Client] = _connect,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = _utc_now,
    make_server: Callable[[Path, Path, str, int], Server] | None = None,
) -> int:
    """Run the chosen command and return the process exit code."""
    configure_logging()
    args = _build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
        if args.command == "ui":
            _serve_ui(cfg, args, make_server)
            return 0
        client = connect(cfg)
        try:
            if args.command == "ping":
                sys.stdout.write(json.dumps(client.ping()) + "\n")
            else:
                run(cfg, client, max_polls=1 if args.once else None, sleep=sleep, now=now)
        finally:
            client.close()
    except ConfigError as err:
        logger.error(str(err))  # noqa: TRY400 - one line, no traceback, is the contract
        return 1
    except BridgeError as err:
        logger.error("ping failed: %s", err)  # noqa: TRY400
        return 1
    return 0
