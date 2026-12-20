"""Upgrades an event store written by an older version. Used only by `oculyx db upgrade`.

Each step is one transaction and ends by setting the new version, so a failure leaves the old version
intact. A backup is written first, next to the original.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from oculyx.memory.store import SCHEMA_VERSION


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _to_2(db: sqlite3.Connection) -> None:
    """Adds human review, the vision model's probability, and alerts."""
    if "review" not in _columns(db, "incidents"):  # some version 1 stores already have it
        db.execute("ALTER TABLE incidents ADD COLUMN review TEXT NOT NULL DEFAULT ''")
    db.execute("ALTER TABLE incidents ADD COLUMN probability REAL")
    db.execute(
        "CREATE TABLE alerts ("
        " id INTEGER PRIMARY KEY,"
        " incident_id TEXT REFERENCES incidents(id) ON DELETE CASCADE,"
        " kind TEXT NOT NULL, severity INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,"
        " created REAL NOT NULL, delivery TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,"
        " error TEXT NOT NULL DEFAULT '', acknowledged REAL)"
    )
    db.execute("CREATE INDEX alerts_incident ON alerts(incident_id)")


STEPS: dict[int, Callable[[sqlite3.Connection], None]] = {1: _to_2}


def version(path: Path) -> int:
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
        return int(db.execute("PRAGMA user_version").fetchone()[0])


def upgrade(path: Path) -> Path | None:
    """Bring the store at `path` up to date. Returns the backup, or None if there was nothing to do."""
    current = version(path)
    if current == SCHEMA_VERSION:
        return None
    if current not in STEPS:
        raise RuntimeError(f"no upgrade path from schema {current} to {SCHEMA_VERSION}")
    backup = path.with_name(f"{path.name}.v{current}.bak")
    if backup.exists():
        raise RuntimeError(f"{backup} already exists; move it away first so it is not overwritten")
    with closing(sqlite3.connect(path)) as db:
        with closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)
        db.isolation_level = None  # explicit transactions, so schema changes roll back with the rest
        while current < SCHEMA_VERSION:
            db.execute("BEGIN IMMEDIATE")
            try:
                STEPS[current](db)
                current += 1
                db.execute(f"PRAGMA user_version={current}")
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
    return backup
