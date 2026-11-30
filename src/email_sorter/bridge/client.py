"""Typed client for the Outlook bridge, with a folder-id cache that outlives bridge restarts."""

from collections.abc import Callable
from typing import Any, Literal, Protocol

from email_sorter.bridge.rpc import RpcSession
from email_sorter.bridge.transport import Transport
from email_sorter.bridge_protocol import (
    GetDetailsParams,
    ItemError,
    ListNewParams,
    MailDetails,
    MailSummary,
    MoveEntry,
    MoveParams,
    ResolveFoldersParams,
)
from email_sorter.errors import BridgeError


class Bridge(Protocol):
    """What the poll needs from the bridge; tests supply an in-memory fake."""

    def resolve_folders(
        self, paths: list[tuple[str, ...]], *, create: bool
    ) -> list[str | ItemError | None]:
        """Folder ids for `paths`, in order; `None` for a missing folder."""
        ...

    def list_new(self, folder_id: str, since: str | None) -> list[MailSummary]:
        """Mails in the folder received at or after `since`."""
        ...

    def get_details(self, entry_ids: list[str]) -> dict[str, MailDetails | ItemError]:
        """Recipients and body of each mail."""
        ...

    def move(self, moves: list[MoveEntry]) -> dict[str, Literal["ok"] | ItemError]:
        """Move each mail to its folder; the outcome per mail."""
        ...


class BridgeClient:
    """Calls the bridge's operations for one Outlook store and remembers folder ids."""

    def __init__(self, start_transport: Callable[[], Transport], store: str) -> None:
        """Remember the store name; no bridge is started until the first call."""
        self._session = RpcSession(start_transport)
        self._store = store
        self._store_id: str | None = None
        self._folder_ids: dict[tuple[str, ...], str] = {}

    def ping(self) -> dict[str, Any]:
        """Ask the bridge to answer; works with Outlook closed."""
        return self._session.call("ping")

    def resolve_folders(
        self, paths: list[tuple[str, ...]], *, create: bool
    ) -> list[str | ItemError | None]:
        """Folder ids for `paths`, in order; only paths not seen before are sent."""
        uncached = [path for path in paths if path not in self._folder_ids]
        fresh: dict[tuple[str, ...], str | ItemError | None] = {}
        if uncached:
            params = ResolveFoldersParams(
                store=self._store, paths=[list(path) for path in uncached], create=create
            )
            result = self._session.call("resolve_folders", params)
            try:
                fresh = dict(zip(uncached, result["folder_ids"], strict=True))
            except ValueError as exc:
                got = len(result["folder_ids"])
                msg = f"resolve_folders sent {len(uncached)} paths, got {got} ids"
                raise BridgeError(msg) from exc
            self._store_id = result["store_id"]
            self._folder_ids.update({p: i for p, i in fresh.items() if isinstance(i, str)})
        return [self._folder_ids.get(path, fresh.get(path)) for path in paths]

    def list_new(self, folder_id: str, since: str | None) -> list[MailSummary]:
        """Mails in the folder received at or after `since`."""
        params = ListNewParams(store_id=self._get_store_id(), folder_id=folder_id, since=since)
        return self._session.call("list_new", params)

    def get_details(self, entry_ids: list[str]) -> dict[str, MailDetails | ItemError]:
        """Recipients and body of each mail."""
        params = GetDetailsParams(store_id=self._get_store_id(), entry_ids=entry_ids)
        details: dict[str, MailDetails | ItemError] = self._session.call("get_details", params)
        missing = [entry_id for entry_id in entry_ids if entry_id not in details]
        if missing:
            msg = f"get_details reply lacks entries {missing}"
            raise BridgeError(msg)
        return details

    def move(self, moves: list[MoveEntry]) -> dict[str, Literal["ok"] | ItemError]:
        """Move each mail to its folder; a failed move forgets its folder id."""
        params = MoveParams(store_id=self._get_store_id(), moves=moves)
        outcomes: dict[str, Literal["ok"] | ItemError] = self._session.call("move", params)
        failed = {m["folder_id"] for m in moves if outcomes.get(m["entry_id"]) != "ok"}
        self._folder_ids = {p: i for p, i in self._folder_ids.items() if i not in failed}
        missing = [m["entry_id"] for m in moves if m["entry_id"] not in outcomes]
        if missing:
            msg = f"move reply lacks outcomes for {missing}; their moves are unconfirmed"
            raise BridgeError(msg)
        return outcomes

    def close(self) -> None:
        """Stop the live bridge; with none live, do nothing."""
        self._session.close()

    def _get_store_id(self) -> str:
        """The store's id, fetched on first need with an empty folder lookup."""
        if self._store_id is not None:
            return self._store_id
        params = ResolveFoldersParams(store=self._store, paths=[], create=False)
        store_id: str = self._session.call("resolve_folders", params)["store_id"]
        self._store_id = store_id
        return store_id
