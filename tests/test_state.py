import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from email_sorter.errors import ConfigError
from email_sorter.state import (
    State,
    advance,
    first_run_state,
    load_state,
    save_state,
    since_utc,
)

T = "2026-11-28T14:00:00Z"
T_PLUS_10 = "2026-11-28T14:10:00Z"


def test_save_then_load_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    state = State(T, {"id1": T, "id2": T_PLUS_10})
    save_state(path, state)
    assert load_state(path) == state


def test_save_then_load_round_trips_null_watermark(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    save_state(path, State(None, {}))
    assert load_state(path) == State(None, {})


def test_save_writes_exact_json(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    save_state(path, State(T, {"id1": T}))
    assert path.read_bytes() == (
        b'{"version": 1, "watermark_utc": "2026-11-28T14:00:00Z",'
        b' "seen": {"id1": "2026-11-28T14:00:00Z"}}'
    )


def test_load_missing_file_is_none(tmp_path: Path) -> None:
    # The issue's outcome for an absent state file: None, not an error.
    assert load_state(tmp_path / "state.json") is None


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b'{"version": 1, "watermark_utc": null', r"not valid JSON \(.*\)"),
        (b"\xff", r"not valid JSON \(.*\)"),
        (b"[]", "state must be a JSON object"),
        (
            b'{"version": 2, "watermark_utc": null, "seen": {}}',
            "unsupported state version, expected 1",
        ),
        (
            b'{"version": 1, "watermark_utc": 5, "seen": {}}',
            "watermark_utc must be a string or null",
        ),
        (
            b'{"version": 1, "watermark_utc": null, "seen": []}',
            "seen must be an object",
        ),
        (
            b'{"version": 1, "watermark_utc": null, "seen": {"a": 1}}',
            "seen must map strings to strings",
        ),
        (
            b'{"version": 1, "watermark_utc": "yesterday", "seen": {}}',
            r"watermark_utc is not a UTC time \(.*\)",
        ),
        (
            b'{"version": 1, "watermark_utc": "2026-11-28T14:00:00+05:00", "seen": {}}',
            r"watermark_utc is not a UTC time \(.*\)",
        ),
        (
            b'{"version": 1, "watermark_utc": null, "seen": {"a": "2026-11-28"}}',
            r"seen time of 'a' is not a UTC time \(.*\)",
        ),
    ],
)
def test_load_invalid_raises_config_error(
    tmp_path: Path,
    content: bytes,
    problem: str,
) -> None:
    path = tmp_path / "state.json"
    path.write_bytes(content)
    with pytest.raises(ConfigError, match=f"^{re.escape(str(path))}: {problem}$"):
        load_state(path)


def test_first_run_now_starts_at_current_time() -> None:
    now = datetime(2026, 11, 28, 14, 5, 59, tzinfo=UTC)
    assert first_run_state("now", now) == State("2026-11-28T14:05:59Z", {})


def test_first_run_backlog_has_no_watermark() -> None:
    now = datetime(2026, 11, 28, 14, 5, 59, tzinfo=UTC)
    assert first_run_state("backlog", now) == State(None, {})


def test_since_subtracts_overlap() -> None:
    assert since_utc(State("2026-11-28T14:05:59Z", {}), 60) == "2026-11-28T14:04:59Z"


def test_since_without_watermark_is_none() -> None:
    assert since_utc(State(None, {}), 60) is None


def test_advance_caps_watermark_at_oldest_unrecorded() -> None:
    result = advance(State(None, {}), {"a": T_PLUS_10}, T, 60)
    assert result.watermark_utc == T


def test_advance_unrecorded_newer_than_recorded_does_not_lift_watermark() -> None:
    result = advance(State(None, {}), {"a": T}, T_PLUS_10, 60)
    assert result.watermark_utc == T


def test_advance_never_moves_watermark_back() -> None:
    result = advance(State(T_PLUS_10, {}), {"a": T}, None, 60)
    assert result.watermark_utc == T_PLUS_10


def test_advance_cap_below_watermark_does_not_move_it_back() -> None:
    result = advance(State(T_PLUS_10, {}), {"a": T_PLUS_10}, T, 60)
    assert result.watermark_utc == T_PLUS_10


def test_advance_without_recorded_mail_keeps_watermark() -> None:
    result = advance(State(T, {}), {}, T_PLUS_10, 60)
    assert result.watermark_utc == T


def test_advance_without_recorded_mail_and_no_watermark_stays_null() -> None:
    assert advance(State(None, {}), {}, T, 60).watermark_utc is None


def test_advance_merges_recorded_into_seen() -> None:
    result = advance(State(T, {"a": T_PLUS_10}), {"b": T_PLUS_10}, None, 60)
    assert result.seen == {"a": T_PLUS_10, "b": T_PLUS_10}


def test_advance_prunes_at_minute_floored_since() -> None:
    # Watermark 14:05:59, overlap 60 s: since 14:04:59, floored 14:04:00.
    seen = {
        "exact": "2026-11-28T14:04:00Z",
        "older": "2026-11-28T14:03:59Z",
        "gap": "2026-11-28T14:04:30Z",
    }
    result = advance(State(None, seen), {"new": "2026-11-28T14:05:59Z"}, None, 60)
    assert result.seen == {
        "exact": "2026-11-28T14:04:00Z",
        "gap": "2026-11-28T14:04:30Z",
        "new": "2026-11-28T14:05:59Z",
    }


def test_advance_with_null_watermark_prunes_nothing() -> None:
    seen = {"a": "2000-01-01T00:00:00Z"}
    assert advance(State(None, seen), {}, T, 60) == State(None, seen)
