"""`list_new` against a fake Outlook table."""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from fake_outlook import FakeComError, FakeNamespace, FakeTable, FakeTableFolder

from email_sorter.bridge_protocol import ListNewParams
from email_sorter.bridge_server.ops import OpContext, list_new

_TAG = "http://schemas.microsoft.com/mapi/proptag/"
_ID = _TAG + "0x66700102"
_TIME = _TAG + "0x0E060040"
_SMTP = _TAG + "0x5D01001F"
_EMAIL = _TAG + "0x0C1F001F"
_BODY = _TAG + "0x1000001F"
_WHEN = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


def _mail(**cells: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "SenderName": "Ann",
        "Subject": "Hi",
        _ID: b"\x01\xab",
        _TIME: _WHEN,
        _SMTP: "ann@x.org",
        _EMAIL: "/O=EX/CN=ann",
        _BODY: "text",
    }
    return base | cells


def _run(
    mails: list[dict[str, Any]], since: str | None = None
) -> tuple[list[Any], FakeTable, FakeTableFolder, FakeNamespace]:
    table = FakeTable(mails)
    folder = FakeTableFolder(table)
    namespace = FakeNamespace([])
    namespace.folders["fid", "sid"] = folder
    ctx = OpContext(namespace=namespace, com_error=FakeComError)
    params: ListNewParams = {"store_id": "sid", "folder_id": "fid", "since": since}
    return list_new(ctx, params), table, folder, namespace


def test_zero_rows_gives_empty_list_without_get_array() -> None:
    result, table, _, namespace = _run([])
    assert result == []
    assert table.get_array_args == []
    assert namespace.folder_lookups == [("fid", "sid")]


def test_two_rows_become_two_summaries_with_columns_in_order() -> None:
    mails = [_mail(), _mail(SenderName="Bob", Subject="Yo", **{_ID: b"\x0f"})]
    result, table, _, _ = _run(mails)
    assert table.Columns.removed_all == 1
    assert table.Columns.names == [
        "SenderName",
        "Subject",
        _ID,
        _TIME,
        _SMTP,
        _EMAIL,
        _BODY,
    ]
    assert table.get_array_args == [2]
    assert result == [
        {
            "entry_id": "01AB",
            "received_utc": "2026-01-02T03:04:05Z",
            "sender_name": "Ann",
            "sender_smtp": "ann@x.org",
            "subject": "Hi",
            "body_prefix": "text",
        },
        {
            "entry_id": "0F",
            "received_utc": "2026-01-02T03:04:05Z",
            "sender_name": "Bob",
            "sender_smtp": "ann@x.org",
            "subject": "Yo",
            "body_prefix": "text",
        },
    ]


def test_since_becomes_a_dasl_filter_floored_to_the_minute() -> None:
    _, _, folder, _ = _run([], since="2026-11-28T14:05:59Z")
    assert folder.filters == [f"""@SQL="{_TIME}" >= '2026-11-28 14:05'"""]


def test_no_since_means_no_filter() -> None:
    _, _, folder, _ = _run([], since=None)
    assert folder.filters == [None]


def test_tz_label_is_ignored_in_received_utc() -> None:
    when = datetime(2026, 3, 4, 5, 6, 7, tzinfo=timezone(timedelta(hours=9)))
    result, _, _, _ = _run([_mail(**{_TIME: when})])
    assert result[0]["received_utc"] == "2026-03-04T05:06:07Z"


def test_none_subject_and_sender_name_become_empty_strings() -> None:
    result, _, _, _ = _run([_mail(SenderName=None, Subject=None)])
    assert (result[0]["sender_name"], result[0]["subject"]) == ("", "")


def test_rows_without_id_or_time_are_skipped() -> None:
    mails = [_mail(**{_ID: None}), _mail(**{_TIME: None}), _mail(Subject="kept")]
    result, _, _, _ = _run(mails)
    assert [row["subject"] for row in result] == ["kept"]


def test_empty_or_missing_smtp_falls_back_to_the_email_column() -> None:
    result, _, _, _ = _run([_mail(**{_SMTP: ""}), _mail(**{_SMTP: None})])
    assert [row["sender_smtp"] for row in result] == ["/O=EX/CN=ann", "/O=EX/CN=ann"]


def test_smtp_wins_over_an_x500_email_column() -> None:
    result, _, _, _ = _run([_mail()])
    assert result[0]["sender_smtp"] == "ann@x.org"


def test_none_body_and_no_sender_addresses_are_null() -> None:
    result, _, _, _ = _run([_mail(**{_BODY: None, _SMTP: None, _EMAIL: None})])
    assert (result[0]["body_prefix"], result[0]["sender_smtp"]) == (None, None)


def test_non_text_body_is_null() -> None:
    result, _, _, _ = _run([_mail(**{_BODY: 42})])
    assert result[0]["body_prefix"] is None
