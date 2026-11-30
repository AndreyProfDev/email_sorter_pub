"""An in-memory `Bridge` that records its calls and can be told to fail."""

from typing import Literal

from email_sorter.bridge_protocol import ItemError, MailDetails, MailSummary, MoveEntry


class FakeBridge:
    """A mailbox of mails; a successful move removes the mail from it.

    `raises` maps a method name to a queue of exceptions: the method pops the head and raises
    it before acting. `move_errors` maps an entry id to the error its move reports.
    `move_then_raise` is raised by `move` after it moved the mails, as for a lost reply.
    """

    def __init__(
        self,
        mails: list[MailSummary],
        details: dict[str, MailDetails | ItemError],
        folder_ids: dict[tuple[str, ...], str | ItemError | None],
    ) -> None:
        self.mails = list(mails)
        self.details = details
        self.folder_ids = folder_ids
        self.raises: dict[str, list[Exception]] = {}
        self.move_errors: dict[str, str] = {}
        self.move_then_raise: Exception | None = None
        self.resolve_calls: list[tuple[list[tuple[str, ...]], bool]] = []
        self.list_new_calls: list[tuple[str, str | None]] = []
        self.get_details_calls: list[list[str]] = []
        self.move_calls: list[list[MoveEntry]] = []

    def _maybe_raise(self, method: str) -> None:
        queue = self.raises.get(method)
        if queue:
            raise queue.pop(0)

    def resolve_folders(
        self, paths: list[tuple[str, ...]], *, create: bool
    ) -> list[str | ItemError | None]:
        """Folder ids for `paths`; `None` for a path the fake does not know."""
        self.resolve_calls.append((paths, create))
        self._maybe_raise("resolve_folders")
        return [self.folder_ids.get(path) for path in paths]

    def list_new(self, folder_id: str, since: str | None) -> list[MailSummary]:
        """Mails received at or after `since`, all of them when it is `None`."""
        self.list_new_calls.append((folder_id, since))
        self._maybe_raise("list_new")
        return [m for m in self.mails if since is None or m["received_utc"] >= since]

    def get_details(self, entry_ids: list[str]) -> dict[str, MailDetails | ItemError]:
        """The configured details of each mail."""
        self.get_details_calls.append(entry_ids)
        self._maybe_raise("get_details")
        return {entry_id: self.details[entry_id] for entry_id in entry_ids}

    def move(self, moves: list[MoveEntry]) -> dict[str, Literal["ok"] | ItemError]:
        """Move each mail unless `move_errors` names it; moved mails leave the mailbox."""
        self.move_calls.append(moves)
        self._maybe_raise("move")
        outcomes: dict[str, Literal["ok"] | ItemError] = {}
        for move in moves:
            entry_id = move["entry_id"]
            if entry_id in self.move_errors:
                outcomes[entry_id] = ItemError(error=self.move_errors[entry_id])
            else:
                self.mails = [m for m in self.mails if m["entry_id"] != entry_id]
                outcomes[entry_id] = "ok"
        if self.move_then_raise is not None:
            raise self.move_then_raise
        return outcomes
