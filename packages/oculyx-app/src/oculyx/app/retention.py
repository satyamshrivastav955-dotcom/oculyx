"""Deletes incidents once they are older than the settings allow, also when Oculyx runs for months."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from oculyx.memory.store import EventStore

log = logging.getLogger(__name__)
CHECK_EVERY_S = 3600.0


@contextmanager
def retention(store: EventStore, evidence: Path, days: int, every_s: float = CHECK_EVERY_S) -> Iterator[None]:
    """Forget what is too old at once, and then every hour. A failure must not stop the monitoring."""
    closing = threading.Event()

    def loop() -> None:
        while True:
            try:
                if deleted := store.purge(time.time() - days * 86400, evidence):
                    log.info("deleted %s incident(s) older than %s days", deleted, days)
            except Exception:
                log.exception("could not delete old incidents")
            if closing.wait(every_s):
                return

    thread = threading.Thread(target=loop, name="oculyx-retention", daemon=True)
    thread.start()
    try:
        yield
    finally:
        closing.set()
        thread.join()
