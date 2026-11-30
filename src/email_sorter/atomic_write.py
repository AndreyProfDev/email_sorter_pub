"""Atomic file replacement."""

import os
import stat
from collections.abc import Callable
from pathlib import Path
from tempfile import mkstemp


def write_atomic(
    path: Path,
    data: bytes,
    *,
    replace: Callable[[str, Path], None] = os.replace,
    fsync: Callable[[int], None] = os.fsync,
) -> None:
    """Write `data` to `path` so readers see the old file or the new one.

    The bytes go to a temporary file next to `path`, which then replaces it.
    If the replacement fails, the temporary file is removed and the error is
    re-raised, leaving `path` untouched.

    Args:
        path: Target file.
        data: Bytes to write.
        replace: Moves the temporary file onto `path`; a parameter so tests
            can observe the call.
        fsync: Forces the temporary file's bytes to disk before the
            replacement, so a crash cannot leave an empty or partial file; a
            parameter so tests can observe the call.
    """
    fd, name = mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
            tmp.flush()
            fsync(tmp.fileno())
        # mkstemp makes the file 0600; keep the mode of the file being replaced.
        # A new file keeps 0600: state is private to the owner.
        try:
            mode = stat.S_IMODE(path.stat().st_mode)
        except FileNotFoundError:
            pass
        else:
            Path(name).chmod(mode)
        replace(name, path)
    except BaseException:
        Path(name).unlink()
        raise
