"""Non-blocking OS lock for cooperating index writers on the same local filesystem."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from myrag.exceptions import MyRAGError


class IndexWriterBusyError(MyRAGError):
    """Another cooperating process is updating this index."""

    status_code = 409
    error_code = "index_writer_busy"


@contextmanager
def index_writer_lock(index_dir: Path) -> Iterator[None]:
    """Hold an OS-managed exclusive lock; process exit releases it automatically.

    The lock file must never be removed while processes may be running. All writers
    must use the same canonical index directory and cooperate with this lock.
    """
    index_dir.mkdir(parents=True, exist_ok=True)
    with (index_dir / ".writer.lock").open("a+b") as lock_file:
        lock_file.seek(0)
        if os.name == "nt":
            import msvcrt

            # Lock a fixed byte, including for a newly created empty file.
            try:
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise IndexWriterBusyError("Index đang được cập nhật.") from exc
        else:
            import fcntl

            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # type: ignore[attr-defined]
            except BlockingIOError as exc:
                raise IndexWriterBusyError("Index đang được cập nhật.") from exc
        try:
            yield
        finally:
            if os.name == "nt":
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined]
