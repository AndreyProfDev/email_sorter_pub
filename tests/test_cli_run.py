import logging
from pathlib import Path

import pytest
from cli_helpers import FOLDERS, NEWS, NOW, config, drive, mail
from fake_mailbox import FakeBridge

from email_sorter.bridge_protocol import ItemError, MailDetails, MailSummary, MoveEntry
from email_sorter.cli import run
from email_sorter.errors import BridgeError, ConfigError, OutlookUnavailable
from email_sorter.state import State, load_state, save_state

INVOICE = MailDetails(recipients=[], body="an invoice")


class StopLoopError(Exception):
    pass


def three_mails() -> list[MailSummary]:
    return [
        mail("m1", "news@x.com", "2026-01-01T10:00:00Z"),
        mail("m2", "boss@x.com", "2026-01-01T10:00:10Z"),
        mail("m3", "other@x.com", "2026-01-01T10:00:20Z"),
    ]


def warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def test_end_to_end_moves_two_records_three_and_idles_on_poll_two(tmp_path: Path) -> None:
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, FOLDERS)
    slept = drive(config(tmp_path), bridge)
    assert slept == [7]
    assert bridge.move_calls == [
        [MoveEntry(entry_id="m1", folder_id="f1"), MoveEntry(entry_id="m2", folder_id="f2")]
    ]
    assert bridge.get_details_calls == [["m2"]]
    assert [m["entry_id"] for m in bridge.mails] == ["m3"]
    assert bridge.list_new_calls == [("src", None), ("src", "2026-01-01T09:59:20Z")]
    state = load_state(tmp_path / "state.json")
    assert state is not None
    assert state.seen.keys() == {"m1", "m2", "m3"}


def test_existing_state_is_used_instead_of_the_first_run(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    save_state(cfg.state_file, State("2026-01-01T10:00:00Z", {}))
    bridge = FakeBridge([], {}, FOLDERS)
    drive(cfg, bridge, polls=1)
    assert bridge.list_new_calls == [("src", "2026-01-01T09:59:00Z")]


def test_crash_after_move_leaves_no_state_and_poll_two_reevaluates_the_rest(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, FOLDERS)
    bridge.move_then_raise = BridgeError("lost reply")
    drive(config(tmp_path), bridge)
    assert warnings(caplog) == ["poll failed: lost reply"]
    assert len(bridge.move_calls) == 1
    assert bridge.list_new_calls == [("src", None), ("src", None)]
    state = load_state(tmp_path / "state.json")
    assert state is not None
    assert state.seen.keys() == {"m3"}


def test_a_failed_move_stays_listed_while_a_later_mail_moves(tmp_path: Path) -> None:
    mails = [mail("m1", "news@x.com"), mail("m2", "boss@x.com", "2026-01-01T10:10:00Z")]
    bridge = FakeBridge(mails, {"m2": INVOICE}, FOLDERS)
    bridge.move_errors["m1"] = "locked"
    drive(config(tmp_path), bridge, between=[bridge.move_errors.clear])
    assert bridge.move_calls == [
        [MoveEntry(entry_id="m1", folder_id="f1"), MoveEntry(entry_id="m2", folder_id="f2")],
        [MoveEntry(entry_id="m1", folder_id="f1")],
    ]
    assert bridge.mails == []
    state = load_state(tmp_path / "state.json")
    assert state is not None
    assert "m1" in state.seen


def test_outlook_unavailable_on_poll_one_is_retried(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, FOLDERS)
    bridge.raises["list_new"] = [OutlookUnavailable("outlook closed")]
    drive(config(tmp_path), bridge)
    assert warnings(caplog) == ["poll failed: outlook closed"]
    assert [m["entry_id"] for m in bridge.mails] == ["m3"]
    assert [create for _, create in bridge.resolve_calls] == [False, True]


def test_source_resolve_failure_is_retried_on_poll_two(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, FOLDERS)
    bridge.raises["resolve_folders"] = [OutlookUnavailable("outlook closed")]
    drive(config(tmp_path), bridge)
    assert warnings(caplog) == ["poll failed: outlook closed"]
    assert [m["entry_id"] for m in bridge.mails] == ["m3"]
    assert [create for _, create in bridge.resolve_calls] == [False, False, True]


def test_source_resolve_error_entry_warns_and_retries(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folders = FOLDERS | {("Inbox",): ItemError(error="busy")}
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, folders)
    drive(config(tmp_path), bridge, between=[lambda: folders.update({("Inbox",): "src"})])
    assert warnings(caplog) == ["poll failed: busy"]
    assert [m["entry_id"] for m in bridge.mails] == ["m3"]


def test_missing_source_folder_is_a_config_error(tmp_path: Path) -> None:
    bridge = FakeBridge([], {}, {})
    with pytest.raises(ConfigError) as err:
        drive(config(tmp_path), bridge)
    assert str(err.value) == "source folder Inbox not found in store S"


def test_target_that_cannot_resolve_is_retried_while_the_other_moves(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folders = FOLDERS | {NEWS: ItemError(error="no access")}
    bridge = FakeBridge(three_mails(), {"m2": INVOICE}, folders)
    cfg = config(tmp_path)
    drive(cfg, bridge, polls=1)
    assert warnings(caplog) == ["cannot resolve target Mail/News for rule 1: no access"]
    assert bridge.move_calls == [[MoveEntry(entry_id="m2", folder_id="f2")]]
    state = load_state(cfg.state_file)
    assert state is not None
    assert state.seen.keys() == {"m3", "m2"}
    folders[NEWS] = "f1"
    drive(cfg, bridge, polls=1)
    assert bridge.resolve_calls[-1] == ([NEWS], True)
    assert bridge.move_calls[-1] == [MoveEntry(entry_id="m1", folder_id="f1")]


def test_250_mails_needing_details_make_three_requests(tmp_path: Path) -> None:
    mails = [mail(f"m{i}", "boss@x.com") for i in range(250)]
    bridge = FakeBridge(mails, {m["entry_id"]: INVOICE for m in mails}, FOLDERS)
    drive(config(tmp_path), bridge, polls=1)
    assert [len(call) for call in bridge.get_details_calls] == [100, 100, 50]
    assert [len(call) for call in bridge.move_calls] == [100, 100, 50]


def test_first_run_now_is_saved_before_any_poll_succeeds(tmp_path: Path) -> None:
    bridge = FakeBridge([], {}, FOLDERS)
    bridge.raises["resolve_folders"] = [OutlookUnavailable("down")] * 2
    cfg = config(tmp_path, first_run="now")
    drive(cfg, bridge)
    assert load_state(cfg.state_file) == State("2026-01-01T09:00:00Z", {})


def test_empty_target_root_resolves_the_rule_folder_alone(tmp_path: Path) -> None:
    folders = FOLDERS | {("News",): "f9"}
    bridge = FakeBridge([mail("m1", "news@x.com")], {}, folders)
    drive(config(tmp_path, target_root=""), bridge, polls=1)
    assert bridge.resolve_calls[-1] == ([("News",)], True)
    assert bridge.move_calls == [[MoveEntry(entry_id="m1", folder_id="f9")]]


def test_without_max_polls_the_loop_runs_until_something_stops_it(tmp_path: Path) -> None:
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise StopLoopError

    with pytest.raises(StopLoopError):
        run(
            config(tmp_path),
            FakeBridge([], {}, FOLDERS),
            max_polls=None,
            sleep=sleep,
            now=lambda: NOW,
        )
    assert sleeps == [7, 7, 7]
