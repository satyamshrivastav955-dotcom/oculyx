"""One monitor per event store.

Two monitors would mark each other's sessions as crashed and mix two timelines. The operating system
releases this lock when the process ends, however it ends, so a crash cannot leave a stale one behind.
Windows may need a moment for that, and a program that was just restarted must not be turned away because
of it: the lock is asked for again for a few seconds.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class AlreadyMonitoring(RuntimeError):
    """Another process is monitoring into the same store."""


@contextmanager
def monitor_lock(directory: Path, wait_s: float = 3.0) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "monitor.lock").open("a+b") as fh:
        give_up = time.monotonic() + wait_s
        while True:
            try:
                _lock(fh.fileno())
                break
            except OSError as exc:
                if time.monotonic() >= give_up:
                    raise AlreadyMonitoring(
                        "another Oculyx is already monitoring on this computer; stop it first"
                    ) from exc
            time.sleep(0.05)
        try:
            yield
        finally:
            _unlock(fh.fileno())


if sys.platform == "win32":
    import msvcrt
    import os

    def _lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)
