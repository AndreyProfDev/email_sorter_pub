"""Message shapes the Linux bridge client and the Windows bridge server share.

Standard library only: Windows installs this package without its dependencies.
"""

from typing import Literal, TypedDict


class Recipient(TypedDict):
    """One to/cc recipient of a mail."""

    type: Literal["to", "cc"]
    name: str
    smtp: str


class MailSummary(TypedDict):
    """One `list_new` row."""

    entry_id: str
    received_utc: str
    sender_name: str
    sender_smtp: str | None
    subject: str
    body_prefix: str | None


class MailDetails(TypedDict):
    """One successful `get_details` entry."""

    recipients: list[Recipient]
    body: str


class ItemError(TypedDict):
    """A per-item failure inside an otherwise successful reply."""

    error: str


class MoveEntry(TypedDict):
    """One mail and the folder it moves to."""

    entry_id: str
    folder_id: str


class PingParams(TypedDict):
    """Params of `ping`: none."""


class ResolveFoldersParams(TypedDict):
    """Params of `resolve_folders`."""

    store: str
    paths: list[list[str]]
    create: bool


class ListNewParams(TypedDict):
    """Params of `list_new`."""

    store_id: str
    folder_id: str
    since: str | None


class GetDetailsParams(TypedDict):
    """Params of `get_details`."""

    store_id: str
    entry_ids: list[str]


class MoveParams(TypedDict):
    """Params of `move`."""

    store_id: str
    moves: list[MoveEntry]
