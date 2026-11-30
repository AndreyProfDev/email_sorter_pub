"""In-memory stand-ins for the Outlook COM objects the bridge ops touch."""

from collections.abc import Iterator
from typing import Any


class FakeComError(Exception):
    """Stands for `pywintypes.com_error`."""


class FakeFolders:
    """A folder's child list: iterable, with `Add` that can be made to fail."""

    def __init__(self, children: list["FakeFolder"], add_errors: dict[str, str]) -> None:
        self.children = children
        self.add_errors = add_errors
        self.added: list[str] = []

    def __iter__(self) -> Iterator["FakeFolder"]:
        return iter(self.children)

    def Add(self, name: str) -> "FakeFolder":  # noqa: N802
        """Create a child, or raise `FakeComError` when `name` is in `add_errors`."""
        self.added.append(name)
        if name in self.add_errors:
            raise FakeComError(self.add_errors[name])
        child = FakeFolder(name, f"id-new-{name}")
        self.children.append(child)
        return child


class FakeFolder:
    """A folder with a name, an EntryID and children."""

    def __init__(
        self,
        name: str,
        entry_id: str,
        children: list["FakeFolder"] | None = None,
        add_errors: dict[str, str] | None = None,
    ) -> None:
        self.Name = name
        self.EntryID = entry_id
        self.Folders = FakeFolders(children or [], add_errors or {})


class FakeStore:
    """A store with a display name, an id and a root folder."""

    def __init__(self, display_name: str, store_id: str, root: FakeFolder | None = None) -> None:
        self.DisplayName = display_name
        self.StoreID = store_id
        self.root = root or FakeFolder("root", f"root-{store_id}")

    def GetRootFolder(self) -> FakeFolder:  # noqa: N802
        """Return the root folder."""
        return self.root


class FakeColumns:
    """A table's column list; records the order of `Add` calls."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.removed_all = 0

    def RemoveAll(self) -> None:  # noqa: N802
        """Clear the columns."""
        self.removed_all += 1
        self.names.clear()

    def Add(self, name: str) -> None:  # noqa: N802
        """Append a column."""
        self.names.append(name)


class FakeTable:
    """A table whose rows are dicts keyed by column name; `GetArray` is rows of cells."""

    def __init__(self, mails: list[dict[str, Any]]) -> None:
        self.mails = mails
        self.Columns = FakeColumns()
        self.get_array_args: list[int] = []

    def GetRowCount(self) -> int:  # noqa: N802
        """Return the number of mails."""
        return len(self.mails)

    def GetArray(self, count: int) -> tuple[tuple[Any, ...], ...]:  # noqa: N802
        """Return `count` rows, each in the order the columns were added."""
        self.get_array_args.append(count)
        return tuple(
            tuple(mail.get(name) for name in self.Columns.names) for mail in self.mails[:count]
        )


class FakeTableFolder:
    """A folder reached by `GetFolderFromID`; records the filter given to `GetTable`."""

    def __init__(self, table: FakeTable) -> None:
        self.table = table
        self.filters: list[str | None] = []

    def GetTable(self, filter: str | None = None) -> FakeTable:  # noqa: A002, N802
        """Record the filter and return the table."""
        self.filters.append(filter)
        return self.table


class FakeAccessor:
    """A recipient's `PropertyAccessor`: returns a value, or raises when it is an exception."""

    def __init__(self, value: str | Exception | None) -> None:
        self.value = value
        self.tags: list[str] = []

    def GetProperty(self, tag: str) -> str | None:  # noqa: N802
        """Return the value, or raise it."""
        self.tags.append(tag)
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class FakeRecipient:
    """A recipient with a type, a display name, an `Address` and a property accessor."""

    def __init__(
        self, type_: int, name: str, address: str, smtp: str | Exception | None = None
    ) -> None:
        self.Type = type_
        self.Name = name
        self.Address = address
        self.PropertyAccessor = FakeAccessor(smtp)


class FakeItem:
    """A mail with a body and recipients; `Move` records the folder."""

    def __init__(
        self,
        body: str = "",
        recipients: list[FakeRecipient] | None = None,
        move_error: str | None = None,
    ) -> None:
        self.Body = body
        self.Recipients = recipients or []
        self.move_error = move_error
        self.moved_to: list[Any] = []

    def Move(self, folder: Any) -> None:  # noqa: N802
        """Record the target folder, or raise `FakeComError`."""
        if self.move_error is not None:
            raise FakeComError(self.move_error)
        self.moved_to.append(folder)


class FakeNamespace:
    """The MAPI namespace: its stores, and the folders and items its lookups find."""

    def __init__(self, stores: list[FakeStore]) -> None:
        self.Stores: Any = stores
        self.folders: dict[tuple[str, str], Any] = {}
        self.items: dict[tuple[str, str], FakeItem] = {}
        self.folder_lookups: list[tuple[str, str]] = []
        self.item_lookups: list[tuple[str, str]] = []

    def GetFolderFromID(self, folder_id: str, store_id: str) -> Any:  # noqa: N802
        """Return the folder registered for the ids; `FakeComError` for an unknown one."""
        self.folder_lookups.append((folder_id, store_id))
        if (folder_id, store_id) not in self.folders:
            message = f"no folder {folder_id}"
            raise FakeComError(message)
        return self.folders[folder_id, store_id]

    def GetItemFromID(self, entry_id: str, store_id: str) -> FakeItem:  # noqa: N802
        """Return the item registered for the ids; `FakeComError` for one that is gone."""
        self.item_lookups.append((entry_id, store_id))
        if (entry_id, store_id) not in self.items:
            message = f"item {entry_id} gone"
            raise FakeComError(message)
        return self.items[entry_id, store_id]
