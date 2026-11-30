import os
from pathlib import Path
from typing import Any

import pytest

from email_sorter.atomic_write import write_atomic


def test_replaces_target(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    target.write_bytes(b"old")
    write_atomic(target, b"new")
    assert target.read_bytes() == b"new"
    assert list(tmp_path.iterdir()) == [target]


def test_keeps_mode_of_replaced_file(tmp_path: Path) -> None:
    target = tmp_path / "rules.yaml"
    target.write_bytes(b"old")
    target.chmod(0o644)
    write_atomic(target, b"new")
    assert target.stat().st_mode & 0o777 == 0o644


def test_new_file_is_written_owner_only(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    write_atomic(target, b"new")
    assert target.read_bytes() == b"new"
    assert target.stat().st_mode & 0o777 == 0o600


def test_target_directory_raises_and_leaves_no_temp_file(tmp_path: Path) -> None:
    target = tmp_path / "dir"
    target.mkdir()
    with pytest.raises(OSError):  # noqa: PT011
        write_atomic(target, b"data")
    assert list(tmp_path.iterdir()) == [target]


def test_failed_write_raises_and_leaves_no_temp_file(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    not_bytes: Any = "text"
    with pytest.raises(TypeError):
        write_atomic(target, not_bytes)
    assert list(tmp_path.iterdir()) == []


def test_data_is_flushed_and_fsynced_before_replace(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    events: list[tuple[str, int]] = []

    def fake_fsync(fd: int) -> None:
        events.append(("fsync", os.fstat(fd).st_size))

    def fake_replace(src: str, dst: Path) -> None:
        events.append(("replace", 0))

    write_atomic(target, b"payload", replace=fake_replace, fsync=fake_fsync)
    assert events == [("fsync", len(b"payload")), ("replace", 0)]


def test_temp_file_is_beside_target(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    seen: list[tuple[Path, bytes]] = []

    def fake_replace(src: str, dst: Path) -> None:
        seen.append((Path(src), Path(src).read_bytes()))
        assert dst == target

    write_atomic(target, b"payload", replace=fake_replace)
    ((src, content),) = seen
    assert src.parent == tmp_path
    assert content == b"payload"
