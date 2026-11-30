"""The only module that touches ruamel.yaml's untyped API: load, dump, line numbers, errors."""

import sys
from io import BytesIO
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from email_sorter.errors import ConfigError


def make_yaml() -> YAML:
    """Return a round-trip YAML codec that keeps quotes and the file's indent style."""
    yaml = YAML()
    yaml.preserve_quotes = True
    yaml.indent(sequence=4, offset=2)
    yaml.width = sys.maxsize
    return yaml


def at(path: Path, line: int | None, problem: str) -> ConfigError:
    """Build a ConfigError naming the file and, when known, the 1-based line."""
    if line is None:
        return ConfigError(f"{path}: {problem}")
    return ConfigError(f"{path}:{line}: {problem}")


def error_line(err: YAMLError) -> int | None:
    """Return the 1-based line a YAML error points at, or None when it carries no mark."""
    if isinstance(err, MarkedYAMLError):
        e: Any = err
        if e.problem_mark is not None:
            line: int = e.problem_mark.line + 1
            return line
    return None


def parse_text(text: str) -> object:
    """Parse YAML text into a round-trip tree; empty text gives None."""
    yaml: Any = make_yaml()
    return yaml.load(text)


def read_document(path: Path) -> tuple[object, bytes]:
    """Read and parse a YAML file, returning the tree and the bytes parsed.

    Raises ConfigError if the file is missing or malformed.
    """
    try:
        data = path.read_bytes()
        text = data.decode()
    except FileNotFoundError:
        raise at(path, None, "file not found") from None
    except UnicodeDecodeError as err:
        raise at(path, None, f"not valid UTF-8 ({err})") from err
    try:
        return parse_text(text), data
    except YAMLError as err:
        raise at(path, error_line(err), f"invalid YAML ({type(err).__name__})") from err


def dump_document(doc: object) -> bytes:
    """Serialize a loaded document back to UTF-8 bytes."""
    yaml: Any = make_yaml()
    stream = BytesIO()
    yaml.dump(doc, stream)
    return stream.getvalue()


def key_line(node: CommentedMap, key: object) -> int:
    """Return the 1-based line of a mapping's key."""
    n: Any = node
    line: int = n.lc.key(key)[0] + 1
    return line


def item_line(node: CommentedSeq, i: int) -> int:
    """Return the 1-based line of a list item."""
    n: Any = node
    line: int = n.lc.item(i)[0] + 1
    return line


def map_line(node: CommentedMap) -> int:
    """Return the 1-based line where a mapping starts."""
    n: Any = node
    line: int = n.lc.line + 1
    return line


def insert_first(node: CommentedMap, key: str, value: int) -> None:
    """Insert a key as the mapping's first key, ahead of any comment on the others."""
    n: Any = node
    n.insert(0, key, value)


def flow_seq(values: list[str]) -> CommentedSeq:
    """Build a one-line `["a", "b"]` list of double-quoted values."""
    seq = CommentedSeq(DoubleQuotedScalarString(v) for v in values)
    s: Any = seq
    s.fa.set_flow_style()
    return seq


def set_values(seq: CommentedSeq, values: list[str]) -> None:
    """Replace a list's items in place; a value already in the list keeps its item and quoting."""
    s: Any = seq
    members: list[str] = list(s)
    kept = {str(item): item for item in members}
    s[:] = [kept[v] if v in kept else DoubleQuotedScalarString(v) for v in values]


def delete_key(node: CommentedMap, key: object) -> None:
    """Delete a key together with the comment entry ruamel leaves behind."""
    n: Any = node
    del n[key]
    n.ca.items.pop(key, None)


def rename_key(node: CommentedMap, old: str, new: str) -> None:
    """Rename a key keeping its position, its value and its end-of-line comment."""
    n: Any = node
    _reinsert(node, old, new, list(n).index(old))


def move_key(node: CommentedMap, key: str, position: int) -> None:
    """Move a key to a position, keeping its value and its end-of-line comment."""
    _reinsert(node, key, key, position)


def _reinsert(node: CommentedMap, old: str, new: str, position: int) -> None:
    """Remove `old` and insert it as `new` at `position` with its value and comment entry."""
    n: Any = node
    value = n[old]
    comment = n.ca.items.get(old)
    delete_key(node, old)
    n.insert(position, new, value)
    if comment is not None:
        n.ca.items[new] = comment
