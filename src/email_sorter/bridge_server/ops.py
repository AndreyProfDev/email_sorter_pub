"""Primitive Outlook operations the bridge executes; all rule logic lives elsewhere."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from email_sorter.bridge_protocol import (
    GetDetailsParams,
    ItemError,
    ListNewParams,
    MailDetails,
    MailSummary,
    MoveEntry,
    MoveParams,
    Recipient,
    ResolveFoldersParams,
)


@dataclass(frozen=True)
class OpContext:
    """The Outlook namespace and the COM error class an op catches per item."""

    namespace: Any
    com_error: type[Exception]


class OpError(Exception):
    """An op failure that the server sends as a JSON-RPC error with this code."""

    def __init__(self, code: int, message: str, data: object) -> None:
        """Keep the error's code, message and data."""
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


def _find_store(ctx: OpContext, name: str) -> Any:  # noqa: ANN401
    stores = list(ctx.namespace.Stores)
    for store in stores:
        if store.DisplayName == name:
            return store
    message = f"unknown store '{name}'"
    raise OpError(-32004, message, [s.DisplayName for s in stores])


def _resolve_path(
    ctx: OpContext,
    root: Any,  # noqa: ANN401
    path: list[str],
    *,
    create: bool,
) -> str | dict[str, str] | None:
    folder = root
    for name in path:
        child = next((f for f in folder.Folders if f.Name.casefold() == name.casefold()), None)
        if child is None:
            if not create:
                return None
            try:
                child = folder.Folders.Add(name)
            except ctx.com_error as exc:
                return {"error": str(exc)}
        folder = child
    return str(folder.EntryID)


def resolve_folders(ctx: OpContext, params: ResolveFoldersParams) -> dict[str, object]:
    """Map each folder path of a store to its EntryID, creating missing folders if asked."""
    store = _find_store(ctx, params["store"])
    root = store.GetRootFolder()
    folder_ids = [
        _resolve_path(ctx, root, path, create=params["create"]) for path in params["paths"]
    ]
    return {"store_id": store.StoreID, "folder_ids": folder_ids}


_PROPTAG = "http://schemas.microsoft.com/mapi/proptag/"
_DELIVERY_TIME = _PROPTAG + "0x0E060040"
# Row order below is the `Columns.Add` order; `_summary` indexes by it.
_COLUMNS = (
    "SenderName",
    "Subject",
    _PROPTAG + "0x66700102",
    _DELIVERY_TIME,
    _PROPTAG + "0x5D01001F",
    _PROPTAG + "0x0C1F001F",
    _PROPTAG + "0x1000001F",
)


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _optional_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _summary(row: Sequence[Any]) -> MailSummary | None:
    name, subject, raw_id, received, smtp, email, body = row
    if raw_id is None or received is None:
        # The issue's rule: no long-term id or delivery time, no `seen` key or watermark.
        return None
    return {
        "entry_id": bytes(raw_id).hex().upper(),
        "received_utc": received.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sender_name": _text(name),
        "sender_smtp": _optional_text(smtp or email),
        "subject": _text(subject),
        "body_prefix": _optional_text(body),
    }


def list_new(ctx: OpContext, params: ListNewParams) -> list[MailSummary]:
    """List the mails of a folder received at or after `since`, from one Table read."""
    folder = ctx.namespace.GetFolderFromID(params["folder_id"], params["store_id"])
    since = params["since"]
    if since is None:
        table = folder.GetTable()
    else:
        floored = datetime.fromisoformat(since).strftime("%Y-%m-%d %H:%M")
        table = folder.GetTable(f"""@SQL="{_DELIVERY_TIME}" >= '{floored}'""")
    table.Columns.RemoveAll()
    for column in _COLUMNS:
        table.Columns.Add(column)
    count = table.GetRowCount()
    if count == 0:
        return []
    summaries = (_summary(row) for row in table.GetArray(count))
    return [summary for summary in summaries if summary is not None]


_SMTP_ADDRESS = _PROPTAG + "0x39FE001F"
# Outlook's Recipient.Type: 1 to, 2 cc; 3 (bcc) is left out.
_RECIPIENT_TYPES: dict[int, Literal["to", "cc"]] = {1: "to", 2: "cc"}


def _address(ctx: OpContext, recipient: Any) -> str:  # noqa: ANN401
    try:
        smtp = recipient.PropertyAccessor.GetProperty(_SMTP_ADDRESS)
    except ctx.com_error:
        return str(recipient.Address)
    return str(smtp or recipient.Address)


def _details(ctx: OpContext, item: Any) -> MailDetails:  # noqa: ANN401
    recipients: list[Recipient] = [
        {"type": _RECIPIENT_TYPES[r.Type], "name": r.Name, "smtp": _address(ctx, r)}
        for r in item.Recipients
        if r.Type in _RECIPIENT_TYPES
    ]
    return {"recipients": recipients, "body": item.Body}


def get_details(ctx: OpContext, params: GetDetailsParams) -> dict[str, MailDetails | ItemError]:
    """Read the body and to/cc recipients of each mail; a mail that fails is its own error."""
    results: dict[str, MailDetails | ItemError] = {}
    for entry_id in params["entry_ids"]:
        try:
            item = ctx.namespace.GetItemFromID(entry_id, params["store_id"])
            results[entry_id] = _details(ctx, item)
        except ctx.com_error as exc:
            results[entry_id] = {"error": str(exc)}
    return results


def _target(
    ctx: OpContext,
    store_id: str,
    folder_id: str,
    cache: dict[str, tuple[Any, str | None]],
) -> tuple[Any, str | None]:
    # A failed lookup is cached too, so a bad folder costs one call per request.
    if folder_id not in cache:
        try:
            cache[folder_id] = (ctx.namespace.GetFolderFromID(folder_id, store_id), None)
        except ctx.com_error as exc:
            cache[folder_id] = (None, str(exc))
    return cache[folder_id]


def _move_one(
    ctx: OpContext,
    store_id: str,
    entry: MoveEntry,
    cache: dict[str, tuple[Any, str | None]],
) -> str | ItemError:
    folder, folder_error = _target(ctx, store_id, entry["folder_id"], cache)
    if folder_error is not None:
        return {"error": folder_error}
    try:
        ctx.namespace.GetItemFromID(entry["entry_id"], store_id).Move(folder)
    except ctx.com_error as exc:
        return {"error": str(exc)}
    return "ok"


def move(ctx: OpContext, params: MoveParams) -> dict[str, str | ItemError]:
    """Move each mail to its folder; a failing mail or folder does not stop the rest."""
    cache: dict[str, tuple[Any, str | None]] = {}
    return {
        entry["entry_id"]: _move_one(ctx, params["store_id"], entry, cache)
        for entry in params["moves"]
    }


OPS: dict[str, tuple[frozenset[str], Callable[[OpContext, Any], object]]] = {
    "resolve_folders": (ResolveFoldersParams.__required_keys__, resolve_folders),
    "list_new": (ListNewParams.__required_keys__, list_new),
    "get_details": (GetDetailsParams.__required_keys__, get_details),
    "move": (MoveParams.__required_keys__, move),
}
