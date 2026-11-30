"""Persistent poll state: a watermark plus the mail already checked."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from email_sorter.atomic_write import write_atomic
from email_sorter.errors import ConfigError

_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_VERSION = 1


@dataclass(frozen=True)
class State:
    """What the app remembers between polls.

    Attributes:
        watermark_utc: Receive time (UTC) before which no mail needs listing,
            or None when everything must be listed.
        seen: Entry id to receive time (UTC) of each mail already checked.
    """

    watermark_utc: str | None
    seen: dict[str, str]


def _invalid(path: Path, problem: str) -> ConfigError:
    return ConfigError(f"{path}: {problem}")


def load_state(path: Path) -> State | None:
    """Read the state file.

    Args:
        path: The state file.

    Returns:
        The saved state, or None when there is no file yet.

    Raises:
        ConfigError: The file is not valid state of version 1.
    """
    try:
        loaded: Any = json.loads(path.read_bytes().decode())
    except FileNotFoundError:
        return None
    except ValueError as err:
        raise _invalid(path, f"not valid JSON ({err})") from err
    raw: object = loaded
    if not isinstance(raw, dict):
        raise _invalid(path, "state must be a JSON object")
    data: dict[object, object] = loaded
    if data.get("version") != _VERSION:
        raise _invalid(path, f"unsupported state version, expected {_VERSION}")
    watermark = _read_watermark(path, data.get("watermark_utc"))
    seen_value = data.get("seen")
    if not isinstance(seen_value, dict):
        raise _invalid(path, "seen must be an object")
    seen: dict[object, object] = loaded["seen"]
    entries: dict[str, str] = {}
    for entry_id, received in seen.items():
        if not isinstance(entry_id, str) or not isinstance(received, str):
            raise _invalid(path, "seen must map strings to strings")
        try:
            datetime.strptime(received, _TIME_FORMAT)  # noqa: DTZ007 - format ends in a literal Z
        except ValueError as err:
            raise _invalid(path, f"seen time of {entry_id!r} is not a UTC time ({err})") from err
        entries[entry_id] = received
    return State(watermark, entries)


def _read_watermark(path: Path, value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _invalid(path, "watermark_utc must be a string or null")
    try:
        # Exactly the saved format: a time with an offset or a bare date would
        # be read as a different instant once the "Z" is put back on it.
        datetime.strptime(value, _TIME_FORMAT)  # noqa: DTZ007 - format ends in a literal Z
    except ValueError as err:
        raise _invalid(path, f"watermark_utc is not a UTC time ({err})") from err
    return value


def save_state(path: Path, state: State) -> None:
    """Write the state file atomically.

    Args:
        path: The state file.
        state: State to save.
    """
    document = {
        "version": _VERSION,
        "watermark_utc": state.watermark_utc,
        "seen": state.seen,
    }
    write_atomic(path, json.dumps(document).encode())


def first_run_state(
    first_run: Literal["backlog", "now"],
    now_utc: datetime,
) -> State:
    """Build the state for a run with no state file.

    Args:
        first_run: "backlog" lists all existing mail; "now" lists only mail
            received from `now_utc` on.
        now_utc: The current time, already in UTC.

    Returns:
        A state with nothing seen.
    """
    watermark = now_utc.strftime(_TIME_FORMAT) if first_run == "now" else None
    return State(watermark, {})


def since_utc(state: State, overlap_s: int) -> str | None:
    """Return the earliest receive time the next listing must ask for.

    Args:
        state: Current state.
        overlap_s: Seconds to look back before the watermark.

    Returns:
        The watermark minus `overlap_s`, or None when there is no watermark.
    """
    if state.watermark_utc is None:
        return None
    watermark = datetime.fromisoformat(state.watermark_utc)
    return (watermark - timedelta(seconds=overlap_s)).strftime(_TIME_FORMAT)


def advance(
    state: State,
    recorded: dict[str, str],
    oldest_unrecorded_utc: str | None,
    overlap_s: int,
) -> State:
    """Record a poll's checked mail and move the watermark forward.

    The watermark becomes the newest recorded receive time, but never passes
    the oldest mail that was not recorded (it must be listed again), and never
    moves back. Seen entries older than the next listing can return are
    dropped.

    Args:
        state: State before the poll.
        recorded: Entry id to receive time of each mail checked this poll.
        oldest_unrecorded_utc: Receive time of the oldest mail that failed
            this poll, or None when none did.
        overlap_s: Seconds the next listing looks back before the watermark.

    Returns:
        The state after the poll.
    """
    candidates = [state.watermark_utc]
    if recorded:
        capped = [max(recorded.values())]
        if oldest_unrecorded_utc is not None:
            capped.append(oldest_unrecorded_utc)
        candidates.append(min(capped))
    moved = State(
        max((c for c in candidates if c is not None), default=None),
        state.seen | recorded,
    )
    since = since_utc(moved, overlap_s)
    if since is None:
        return moved
    floor_utc = datetime.fromisoformat(since).replace(second=0).strftime(_TIME_FORMAT)
    return State(
        moved.watermark_utc,
        {k: v for k, v in moved.seen.items() if v >= floor_utc},
    )
