import logging
from pathlib import Path

import pytest
from cli_helpers import FOLDERS, config, drive, errors, mail
from fake_mailbox import FakeBridge

from email_sorter.bridge_protocol import MoveEntry

ADDED = (
    'News:\n  - id: 1\n    from:\n      in: ["news@x.com"]\n  - id: 3\n    from:\n'
    '      in: ["new@x.com"]\n'
)


def reloads(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.INFO and r.getMessage().startswith("rules reloaded")
    ]


def test_a_rule_added_between_polls_moves_the_new_mail(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    cfg = config(tmp_path)
    bridge = FakeBridge([], {}, FOLDERS)

    def add_rule() -> None:
        cfg.rules_file.write_text(ADDED)
        bridge.mails.append(mail("m9", "new@x.com", "2026-01-01T11:00:00Z"))

    drive(cfg, bridge, between=[add_rule])
    assert bridge.move_calls == [[MoveEntry(entry_id="m9", folder_id="f1")]]
    assert reloads(caplog) == ["rules reloaded: 2 rules"]


def test_a_file_made_invalid_logs_once_and_keeps_the_previous_rules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = config(tmp_path)
    bridge = FakeBridge([], {}, FOLDERS)

    def add_rule() -> None:
        cfg.rules_file.write_text(ADDED)
        bridge.mails.append(mail("m8", "new@x.com", "2026-01-01T11:00:00Z"))

    def break_file() -> None:
        cfg.rules_file.write_text("News: [\n")
        bridge.mails.append(mail("m9", "new@x.com", "2026-01-01T12:00:00Z"))

    def another() -> None:
        bridge.mails.append(mail("m10", "new@x.com", "2026-01-01T13:00:00Z"))

    drive(cfg, bridge, polls=4, between=[add_rule, break_file, another])
    [line] = errors(caplog)
    assert str(cfg.rules_file) in line
    assert line.endswith("; keeping the previous rules")
    assert [call[0]["entry_id"] for call in bridge.move_calls] == ["m8", "m9", "m10"]


def test_a_deleted_file_logs_one_error_and_keeps_the_first_rules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cfg = config(tmp_path)
    bridge = FakeBridge([], {}, FOLDERS)

    def delete_file() -> None:
        cfg.rules_file.unlink()
        bridge.mails.append(mail("m9", "news@x.com", "2026-01-01T12:00:00Z"))

    drive(cfg, bridge, polls=3, between=[delete_file])
    [line] = errors(caplog)
    assert line == f"rules file unreadable: {cfg.rules_file}; keeping the previous rules"
    assert bridge.move_calls == [[MoveEntry(entry_id="m9", folder_id="f1")]]


def test_an_unchanged_file_is_not_reloaded(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    drive(config(tmp_path), FakeBridge([], {}, FOLDERS), polls=3)
    assert reloads(caplog) == []
