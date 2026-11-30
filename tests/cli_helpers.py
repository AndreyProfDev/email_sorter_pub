"""Config, log and run-loop helpers shared by the CLI tests."""

import json
import logging
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fake_mailbox import FakeBridge

from email_sorter.bridge_protocol import ItemError, MailSummary
from email_sorter.cli import run
from email_sorter.config import Config

FAKE_BRIDGE = Path(__file__).parent / "fake_bridge.py"
RULES = """\
News:
  - id: 1
    from:
      in: ["news@x.com"]
Work:
  A:
    - id: 2
      body:
        contains: ["invoice"]
"""
NEWS = ("Mail", "News")
WORK = ("Mail", "Work", "A")
FOLDERS: dict[tuple[str, ...], str | ItemError | None] = {
    ("Inbox",): "src",
    NEWS: "f1",
    WORK: "f2",
}
NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def write_config(tmp_path: Path, mode: str = "pong", **overrides: object) -> Path:
    settings: dict[str, object] = {
        "store": "S",
        "source_folder": "Inbox",
        "target_root": "",
        "first_run": "backlog",
        "rules_file": str(tmp_path / "rules.yaml"),
        "state_file": str(tmp_path / "state.json"),
        "poll_interval_s": 0,
        "bridge_command": [sys.executable, "-u", str(FAKE_BRIDGE), mode],
        "bridge_cwd": str(tmp_path),
    }
    settings.update(overrides)
    path = tmp_path / "config.yaml"
    path.write_text(json.dumps({k: v for k, v in settings.items() if v is not None}))
    return path


def write_rules(tmp_path: Path) -> None:
    (tmp_path / "rules.yaml").write_text('News:\n  - id: 1\n    from:\n      in: ["a@x.com"]\n')


def errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]


def mail(entry_id: str, sender: str, received: str = "2026-01-01T10:00:00Z") -> MailSummary:
    return MailSummary(
        entry_id=entry_id,
        received_utc=received,
        sender_name="N",
        sender_smtp=sender,
        subject="s",
        body_prefix=None if sender == "boss@x.com" else "hi",
    )


def config(tmp_path: Path, **overrides: object) -> Config:
    (tmp_path / "rules.yaml").write_text(RULES)
    settings: dict[str, object] = {
        "store": "S",
        "source_folder": ("Inbox",),
        "target_root": ("Mail",),
        "rules_file": tmp_path / "rules.yaml",
        "state_file": tmp_path / "state.json",
        "first_run": "backlog",
        "bridge_command": ["b"],
        "bridge_cwd": "/b",
        "poll_interval_s": 7,
    }
    return Config.model_validate(settings | overrides)


def drive(
    cfg: Config,
    bridge: FakeBridge,
    polls: int = 2,
    between: list[Callable[[], object]] | None = None,
) -> list[float]:
    """Run `polls` polls; the `between` hooks run, in order, as the loop sleeps."""
    slept: list[float] = []
    hooks = iter(between or [])

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        # A loop that honours `max_polls` sleeps at most polls - 1 times; stop one that does not.
        assert len(slept) < polls, "the loop kept polling past max_polls"
        hook = next(hooks, None)
        if hook is not None:
            hook()

    run(cfg, bridge, max_polls=polls, sleep=sleep, now=lambda: NOW)
    return slept
