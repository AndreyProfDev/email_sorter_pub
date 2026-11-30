"""The daemon's settings file: what to read, where to move mail and how to reach the bridge."""

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from email_sorter.errors import ConfigError


class Config(BaseModel):
    """Validated settings; folder paths are tuples of path segments under the store root."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    store: str
    source_folder: tuple[str, ...]
    target_root: tuple[str, ...]
    rules_file: Path
    state_file: Path
    first_run: Literal["backlog", "now"]
    bridge_command: list[str]
    bridge_cwd: str
    poll_interval_s: float = 30
    overlap_s: int = 60
    bridge_timeout_s: float = 10

    @field_validator("source_folder", "target_root", mode="before")
    @classmethod
    def split_path(cls, value: object) -> object:
        """Split a `/`-separated path into segments; "" is the store root, `()`."""
        if not isinstance(value, str):
            return value
        if value == "":
            return ()
        segments = value.split("/")
        if "" in segments:
            msg = f"empty folder name in path {value!r}"
            raise ValueError(msg)
        return tuple(segments)


def load_config(path: Path) -> Config:
    """Read and validate the config file, raising ConfigError if it is missing or invalid."""
    yaml: Any = YAML(typ="safe")
    try:
        document = yaml.load(path)
    except OSError as err:
        msg = f"{path}: cannot read ({err})"
        raise ConfigError(msg) from err
    except YAMLError as err:
        msg = f"{path}: invalid YAML ({type(err).__name__})"
        raise ConfigError(msg) from err
    try:
        return Config.model_validate(document)
    except ValidationError as err:
        msg = f"{path}: {err}"
        raise ConfigError(msg) from err
