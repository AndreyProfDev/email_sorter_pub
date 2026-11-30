"""The edit operations a client may request, as validated models, and the errors they raise."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField

from email_sorter.errors import ConfigError
from email_sorter.rules.model import Field, Operator


class EditError(ConfigError):
    """An operation that does not apply to the rules file as it is."""


class VersionConflict(Exception):  # noqa: N818 - the name is the issue's
    """The rules file changed since the version the operation was based on."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


FolderPath = Annotated[tuple[str, ...], PydanticField(min_length=1)]
Predicates = dict[Field, dict[Operator, list[str]]]


class AddRule(_Model):
    """Append a rule to a folder, creating the folders on the way."""

    type: Literal["add_rule"]
    folder_path: FolderPath
    predicates: Predicates


class UpdateRule(_Model):
    """Replace a rule's predicates, and move it when `folder_path` differs."""

    type: Literal["update_rule"]
    id: int
    predicates: Predicates
    folder_path: FolderPath | None = None


class DeleteRule(_Model):
    """Delete a rule."""

    type: Literal["delete_rule"]
    id: int


class MoveRule(_Model):
    """Swap a rule with its neighbour in the same folder."""

    type: Literal["move_rule"]
    id: int
    direction: Literal["up", "down"]


class RenameFolder(_Model):
    """Rename the last component of a folder path."""

    type: Literal["rename_folder"]
    folder_path: FolderPath
    new_name: str


class DeleteFolder(_Model):
    """Delete a folder and everything under it."""

    type: Literal["delete_folder"]
    folder_path: FolderPath


Op = Annotated[
    AddRule | UpdateRule | DeleteRule | MoveRule | RenameFolder | DeleteFolder,
    PydanticField(discriminator="type"),
]


class OpRequest(_Model):
    """An operation and the file version it is based on."""

    version: str
    op: Op
