import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import override

import pytest
from fake_mailbox import FakeBridge

from email_sorter.bridge_protocol import ItemError, MailDetails, MailSummary, MoveEntry
from email_sorter.config import Config
from email_sorter.poll import BATCH_SIZE, poll_once
from email_sorter.rules.model import Predicate, Rule
from email_sorter.state import State, load_state

NEWS = Rule(1, ("News",), (Predicate("from", "in", ("news@x.com",), ()),))
WORK = Rule(2, ("Work", "A"), (Predicate("body", "contains", ("invoice",), ()),))
RULES = (NEWS, WORK)
FOLDERS: dict[tuple[str, ...], str | ItemError | None] = {
    ("Mail", "News"): "f1",
    ("Mail", "Work", "A"): "f2",
}
INVOICE = MailDetails(recipients=[], body="an invoice")
T0 = datetime(2026, 1, 1, tzinfo=UTC)


def mail(entry_id: str, sender: str, received: str = "2026-01-01T10:00:00Z") -> MailSummary:
    return MailSummary(
        entry_id=entry_id,
        received_utc=received,
        sender_name="N",
        sender_smtp=sender,
        subject="s",
        body_prefix=None if sender == "boss@x.com" else "hi",
    )


def config(tmp_path: Path) -> Config:
    return Config(
        store="S",
        source_folder=("Inbox",),
        target_root=("Mail",),
        rules_file=tmp_path / "rules.yaml",
        state_file=tmp_path / "state.json",
        first_run="backlog",
        bridge_command=["b"],
        bridge_cwd="/b",
    )


def clock(*offsets_ms: int):
    times = iter(T0 + timedelta(milliseconds=ms) for ms in offsets_ms)
    return lambda: next(times)


def run(
    tmp_path: Path,
    bridge: FakeBridge,
    state: State | None = None,
    offsets: tuple[int, ...] = (0,) * 5,
) -> State:
    return poll_once(
        bridge, RULES, config(tmp_path), "src", state or State(None, {}), clock(*offsets)
    )


def test_sorts_saves_and_logs_one_info_line(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mails = [
        mail("m1", "news@x.com", "2026-01-01T10:00:00Z"),
        mail("m2", "boss@x.com", "2026-01-01T10:01:00Z"),
        mail("m3", "other@x.com", "2026-01-01T10:02:00Z"),
    ]
    bridge = FakeBridge(mails, {"m2": INVOICE}, FOLDERS)
    with caplog.at_level(logging.INFO, logger="email_sorter.poll"):
        saved = run(tmp_path, bridge, offsets=(0, 7, 37, 137, 1137))
    assert [r.getMessage() for r in caplog.records] == [
        "poll scanned=3 new=3 details_fetched=1 moved={'Mail/News#1': 1, 'Mail/Work/A#2': 1}"
        " errors=0 list_ms=7 details_ms=30 move_ms=100 elapsed_ms=1137"
    ]
    assert bridge.list_new_calls == [("src", None)]
    assert bridge.get_details_calls == [["m2"]]
    assert bridge.resolve_calls == [([("Mail", "News"), ("Mail", "Work", "A")], True)]
    assert bridge.move_calls == [
        [MoveEntry(entry_id="m1", folder_id="f1"), MoveEntry(entry_id="m2", folder_id="f2")]
    ]
    # All three were recorded; m1 is older than the next listing can return, so it is dropped.
    assert saved == State(
        "2026-01-01T10:02:00Z",
        {"m2": "2026-01-01T10:01:00Z", "m3": "2026-01-01T10:02:00Z"},
    )
    assert load_state(tmp_path / "state.json") == saved


def test_seen_mail_is_skipped_and_nothing_is_requested(tmp_path: Path) -> None:
    bridge = FakeBridge([mail("m1", "boss@x.com")], {}, FOLDERS)
    state = State("2026-01-01T10:00:00Z", {"m1": "2026-01-01T10:00:00Z"})
    saved = run(tmp_path, bridge, state)
    assert bridge.list_new_calls == [("src", "2026-01-01T09:59:00Z")]
    assert bridge.get_details_calls == []
    assert bridge.resolve_calls == []
    assert bridge.move_calls == []
    assert saved == state


def test_details_and_moves_go_in_batches(tmp_path: Path) -> None:
    mails = [mail(f"e{i}", "boss@x.com") for i in range(250)]
    bridge = FakeBridge(mails, {m["entry_id"]: INVOICE for m in mails}, FOLDERS)
    saved = run(tmp_path, bridge)
    assert BATCH_SIZE == 100
    assert [len(c) for c in bridge.get_details_calls] == [100, 100, 50]
    assert [len(c) for c in bridge.move_calls] == [100, 100, 50]
    assert len(bridge.resolve_calls) == 1
    assert len(saved.seen) == 250


def test_details_error_leaves_the_mail_unrecorded_and_caps_the_watermark(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mails = [
        mail("bad", "boss@x.com", "2026-01-01T10:00:00Z"),
        mail("ok", "other@x.com", "2026-01-01T10:05:00Z"),
    ]
    bridge = FakeBridge(mails, {"bad": ItemError(error="gone")}, FOLDERS)
    with caplog.at_level(logging.INFO, logger="email_sorter.poll"):
        saved = run(tmp_path, bridge)
    assert saved == State("2026-01-01T10:00:00Z", {"ok": "2026-01-01T10:05:00Z"})
    assert " errors=1 " in caplog.records[-1].getMessage()
    assert bridge.move_calls == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["cannot read mail bad: gone"]


@pytest.mark.parametrize(
    ("target", "reason"), [(ItemError(error="boom"), "boom"), (None, "not found")]
)
def test_unresolved_target_is_warned_once_and_the_others_still_move(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    target: ItemError | None,
    reason: str,
) -> None:
    mails = [mail("m1", "news@x.com"), mail("a", "boss@x.com"), mail("b", "boss@x.com")]
    folders = {**FOLDERS, ("Mail", "Work", "A"): target}
    bridge = FakeBridge(mails, {"a": INVOICE, "b": INVOICE}, folders)
    with caplog.at_level(logging.INFO, logger="email_sorter.poll"):
        saved = run(tmp_path, bridge)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == [f"cannot resolve target Mail/Work/A for rule 2: {reason}"]
    assert bridge.move_calls == [[MoveEntry(entry_id="m1", folder_id="f1")]]
    assert list(saved.seen) == ["m1"]
    assert "moved={'Mail/News#1': 1} errors=2 " in caplog.records[-1].getMessage()


def test_move_error_for_one_mail_leaves_it_unrecorded(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mails = [mail("m1", "news@x.com", "2026-01-01T10:00:00Z"), mail("m2", "news@x.com")]
    bridge = FakeBridge(mails, {}, FOLDERS)
    bridge.move_errors["m1"] = "locked"
    with caplog.at_level(logging.INFO, logger="email_sorter.poll"):
        saved = run(tmp_path, bridge)
    assert list(saved.seen) == ["m2"]
    assert "moved={'Mail/News#1': 1} errors=1 " in caplog.records[-1].getMessage()
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings == ["cannot move mail m1: locked"]


def test_two_mails_to_one_folder_are_counted_together(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    mails = [mail("m1", "news@x.com"), mail("m2", "news@x.com"), mail("m3", "news@x.com")]
    bridge = FakeBridge(mails, {}, FOLDERS)
    with caplog.at_level(logging.INFO, logger="email_sorter.poll"):
        run(tmp_path, bridge)
    assert "moved={'Mail/News#1': 3} errors=0 " in caplog.records[-1].getMessage()


class ExtraIdBridge(FakeBridge):
    """Answers one folder id more than it was asked for."""

    @override
    def resolve_folders(
        self, paths: list[tuple[str, ...]], *, create: bool
    ) -> list[str | ItemError | None]:
        return [*super().resolve_folders(paths, create=create), "extra"]


def test_a_resolve_reply_of_the_wrong_length_is_an_error(tmp_path: Path) -> None:
    bridge = ExtraIdBridge([mail("m1", "news@x.com")], {}, FOLDERS)
    with pytest.raises(ValueError, match="zip"):
        run(tmp_path, bridge)
    assert bridge.move_calls == []
