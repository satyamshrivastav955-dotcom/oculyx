"""SQLite event store: the durable record of what was watched, what happened and what was decided.

Every incident is written the moment it is suspected, as `pending`, and updated later. A crash can
therefore lose a verdict but not an incident. Times are stored twice: `ts` is seconds into the
session, `wall` is Unix time. For a recorded file, wall time is when it was analysed.

A store from an older version is never changed silently: opening it fails with a message, and
`oculyx db upgrade` (oculyx.memory.migrate) makes a backup and upgrades it.
"""

from __future__ import annotations

import enum
import re
import sqlite3
import threading
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2
_EVIDENCE_NAME = re.compile(r"[0-9a-f]{12}\.(jpg|webm)")
_SCHEMA = """
CREATE TABLE sessions (
  id INTEGER PRIMARY KEY, live INTEGER NOT NULL, source TEXT NOT NULL,
  started REAL NOT NULL, watched_s REAL NOT NULL DEFAULT 0, status TEXT NOT NULL
);
CREATE TABLE incidents (
  id TEXT PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, person INTEGER NOT NULL,
  ts_start REAL NOT NULL, ts_detect REAL NOT NULL, wall REAL NOT NULL,
  verification TEXT NOT NULL, outcome TEXT NOT NULL, outcome_ts REAL, last_seen_ts REAL NOT NULL,
  rule_score REAL NOT NULL, description TEXT NOT NULL DEFAULT '', model TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', keyframe TEXT, clip TEXT,
  review TEXT NOT NULL DEFAULT '', probability REAL
);
CREATE INDEX incidents_wall ON incidents(wall);
CREATE TABLE observations (
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  ts REAL NOT NULL, kind TEXT NOT NULL, person INTEGER NOT NULL, text TEXT NOT NULL, incident_id TEXT
);
CREATE INDEX observations_time ON observations(session_id, ts);
CREATE VIRTUAL TABLE incident_text USING fts5(incident_id UNINDEXED, body, tokenize='porter unicode61');
CREATE TABLE alerts (
  id INTEGER PRIMARY KEY,
  incident_id TEXT REFERENCES incidents(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, severity INTEGER NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
  created REAL NOT NULL, delivery TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '', acknowledged REAL
);
CREATE INDEX alerts_incident ON alerts(incident_id);
"""


class Verification(enum.StrEnum):
    PENDING = "pending"  # waiting for the reasoner
    CONFIRMED = "confirmed"  # the vision model agreed; still not proof
    REJECTED = "rejected"  # the vision model said it was not a fall; kept and searchable
    UNCONFIRMED = "unconfirmed"  # no verdict: model off, failed or unclear


@dataclass(frozen=True)
class SessionRow:
    id: int
    live: bool
    source: str
    started: float
    watched_s: float
    status: str


@dataclass(frozen=True)
class IncidentRow:
    id: str
    session_id: int
    kind: str
    person: int
    ts_start: float
    ts_detect: float
    wall: float
    verification: str
    outcome: str
    outcome_ts: float | None
    last_seen_ts: float
    rule_score: float
    description: str
    model: str
    note: str
    keyframe: str | None
    clip: str | None
    review: str = ""  # what a person decided: "real", "false_alarm" or not reviewed
    probability: float | None = None  # the vision model's own estimate that this was a fall

    @property
    def dismissed(self) -> bool:
        """A person's review always outranks the vision model."""
        if self.review:
            return self.review == "false_alarm"
        return self.verification == Verification.REJECTED

    def wall_at(self, ts: float) -> float:
        """Unix time of a moment in this incident's session."""
        return self.wall + ts - self.ts_start


class Delivery(enum.StrEnum):
    LOCAL = "local"  # dashboard only: no phone is set up
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


@dataclass(frozen=True)
class AlertRow:
    id: int
    incident_id: str | None  # None for problems with the monitor itself
    kind: str
    severity: int
    title: str
    body: str
    created: float
    delivery: str
    attempts: int
    error: str
    acknowledged: float | None


@dataclass(frozen=True)
class ObservationRow:
    id: int
    session_id: int
    ts: float
    kind: str
    person: int
    text: str
    incident_id: str | None


class SchemaError(RuntimeError):
    """The event store was written by another version of Oculyx."""


class EventStore:
    """Safe to share between threads. Other processes can read while one monitors (WAL)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self._db.executescript(f"BEGIN;{_SCHEMA}PRAGMA user_version={SCHEMA_VERSION};COMMIT;")
        elif version != SCHEMA_VERSION:
            self._db.close()
            hint = "run `oculyx db upgrade`" if version < SCHEMA_VERSION else "use a newer Oculyx"
            raise SchemaError(f"{path} has schema {version}, this version needs {SCHEMA_VERSION}: {hint}")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- writing

    def recover(self) -> int:
        """Call when monitoring starts. Closes what a crashed run left open; returns how many verdicts
        were lost. Only one process may monitor into a store at a time."""
        with self._lock, self._db:
            self._db.execute("UPDATE sessions SET status='interrupted' WHERE status='running'")
            return self._db.execute(
                "UPDATE incidents SET verification=?, note='stopped before a verdict' WHERE verification=?",
                (Verification.UNCONFIRMED, Verification.PENDING),
            ).rowcount

    def start_session(self, source: str, live: bool, started: float) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO sessions(live, source, started, status) VALUES (?,?,?,'running')",
                (int(live), source, started),
            )
            return int(cur.lastrowid or 0)

    def heartbeat(self, session_id: int, watched_s: float, status: str = "running") -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE sessions SET watched_s=?, status=? WHERE id=?", (watched_s, status, session_id)
            )

    def add_incident(
        self,
        session_id: int,
        incident_id: str,
        *,
        kind: str,
        person: int,
        ts_start: float,
        ts_detect: float,
        rule_score: float,
    ) -> None:
        with self._lock, self._db:
            started = self._db.execute("SELECT started FROM sessions WHERE id=?", (session_id,)).fetchone()[0]
            self._db.execute(
                "INSERT INTO incidents(id, session_id, kind, person, ts_start, ts_detect, wall, verification,"
                " outcome, last_seen_ts, rule_score) VALUES (?,?,?,?,?,?,?,?,'down',?,?)",
                (
                    incident_id,
                    session_id,
                    kind,
                    person,
                    ts_start,
                    ts_detect,
                    started + ts_start,
                    Verification.PENDING,
                    ts_detect,
                    rule_score,
                ),
            )

    def set_verdict(
        self,
        incident_id: str,
        verification: Verification,
        *,
        model: str = "",
        note: str = "",
        probability: float | None = None,
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE incidents SET verification=?, model=?, note=?, probability=? WHERE id=?",
                (verification, model, note, probability, incident_id),
            )

    def set_description(self, incident_id: str, description: str) -> None:
        """Separate from the verdict, because writing the sentence takes longer than judging."""
        with self._lock, self._db:
            changed = self._db.execute(
                "UPDATE incidents SET description=? WHERE id=?", (description, incident_id)
            ).rowcount
            self._db.execute("DELETE FROM incident_text WHERE incident_id=?", (incident_id,))
            if changed:  # someone may have deleted the incident while the model was writing
                self._db.execute("INSERT INTO incident_text VALUES (?,?)", (incident_id, description))

    def set_evidence(self, incident_id: str, keyframe: str | None = None, clip: str | None = None) -> bool:
        """Name the files that were saved; None leaves what is there. False if there is no such incident."""
        with self._lock, self._db:
            changed = self._db.execute(
                "UPDATE incidents SET keyframe=COALESCE(?, keyframe), clip=COALESCE(?, clip) WHERE id=?",
                (keyframe, clip, incident_id),
            )
        return changed.rowcount > 0

    def set_review(self, incident_id: str, review: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE incidents SET review=? WHERE id=?", (review, incident_id))

    def set_outcome(
        self, incident_id: str, outcome: str, outcome_ts: float | None, last_seen_ts: float
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE incidents SET outcome=?, outcome_ts=?, last_seen_ts=? WHERE id=?",
                (outcome, outcome_ts, last_seen_ts, incident_id),
            )

    def add_observation(
        self, session_id: int, ts: float, kind: str, person: int, text: str, incident_id: str | None
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO observations(session_id, ts, kind, person, text, incident_id)"
                " VALUES (?,?,?,?,?,?)",
                (session_id, ts, kind, person, text, incident_id),
            )

    def add_alert(
        self,
        kind: str,
        severity: int,
        title: str,
        body: str,
        created: float,
        delivery: Delivery,
        incident_id: str | None = None,
    ) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO alerts(incident_id, kind, severity, title, body, created, delivery)"
                " VALUES (?,?,?,?,?,?,?)",
                (incident_id, kind, severity, title, body, created, delivery),
            )
            return int(cur.lastrowid or 0)

    def set_delivery(self, alert_id: int, delivery: Delivery, attempts: int, error: str = "") -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE alerts SET delivery=?, attempts=?, error=? WHERE id=?",
                (delivery, attempts, error[:200], alert_id),
            )

    def acknowledge(self, alert_id: int, now: float) -> bool:
        """Someone has seen it. Acknowledging any alert of an incident covers all of them."""
        with self._lock, self._db:
            row = self._db.execute("SELECT incident_id FROM alerts WHERE id=?", (alert_id,)).fetchone()
            if row is None:
                return False
            self._db.execute(
                "UPDATE alerts SET acknowledged=? WHERE acknowledged IS NULL AND (id=? OR incident_id=?)",
                (now, alert_id, row["incident_id"]),
            )
            return True

    def delete_incident(self, incident_id: str, evidence_root: Path) -> bool:
        """Forget one incident for good: its pictures, its alerts and every line about it."""
        row = self.incident(incident_id)
        if row is None:
            return False
        # Files go before rows: if one cannot be deleted, its row survives and a later try can finish.
        for name in (row.keyframe, row.clip):
            if name:
                (evidence_root / name).unlink(missing_ok=True)
        with self._lock, self._db:
            self._db.execute("DELETE FROM incident_text WHERE incident_id=?", (incident_id,))
            self._db.execute("DELETE FROM observations WHERE incident_id=?", (incident_id,))
            self._db.execute("DELETE FROM incidents WHERE id=?", (incident_id,))
        return True

    def purge(self, before: float, evidence_root: Path) -> int:
        """Retention: forget everything older than `before`, also from a session that is still running.
        A file that another program has open is left for the next time. Returns how many incidents were
        deleted."""
        deleted = 0
        for r in self.incidents(wall=(0.0, before), limit=-1):
            with suppress(OSError):
                deleted += self.delete_incident(r.id, evidence_root)
        with self._lock, self._db:
            self._db.execute(
                "DELETE FROM observations WHERE ts <"
                " (SELECT ? - started FROM sessions WHERE sessions.id = observations.session_id)",
                (before,),
            )
            self._db.execute(
                "DELETE FROM sessions WHERE status!='running' AND started + watched_s < ?"
                " AND id NOT IN (SELECT session_id FROM incidents)",
                (before,),
            )
            self._db.execute("DELETE FROM alerts WHERE incident_id IS NULL AND created < ?", (before,))
        # A crash can leave a picture that no row mentions, and an upgrade leaves a copy of the old store.
        leftovers = [p for p in evidence_root.glob("*") if _EVIDENCE_NAME.fullmatch(p.name)]
        for path in [*leftovers, *self._path.parent.glob(f"{self._path.name}.v*.bak")]:
            with suppress(OSError):
                if path.stat().st_mtime < before:
                    path.unlink()
        return deleted

    # ---- reading

    def sessions(self) -> list[SessionRow]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM sessions ORDER BY started DESC, id DESC").fetchall()
        return [SessionRow(**{**dict(r), "live": bool(r["live"])}) for r in rows]

    def session(self, session_id: int) -> SessionRow:
        with self._lock:
            r = self._db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if r is None:
            raise KeyError(session_id)
        return SessionRow(**{**dict(r), "live": bool(r["live"])})

    def incident(self, incident_id: str) -> IncidentRow | None:
        rows = self._incidents("id=?", [incident_id], None, None, None, 1)
        return rows[0] if rows else None

    def incidents(
        self,
        *,
        session_id: int | None = None,
        wall: tuple[float, float] | None = None,
        ts: tuple[float, float] | None = None,
        limit: int = 200,
    ) -> list[IncidentRow]:
        """Newest first."""
        rows = self._incidents("1=1", [], session_id, wall, ts, limit)
        return rows

    def search(
        self,
        text: str,
        *,
        session_id: int | None = None,
        wall: tuple[float, float] | None = None,
        ts: tuple[float, float] | None = None,
        limit: int = 200,
    ) -> list[IncidentRow]:
        """Incidents whose description contains any of the words (stemmed), best match first."""
        words = re.findall(r"\w+", text.lower())
        if not words:
            return []
        query = " OR ".join(f'"{w}"' for w in words)  # quoted: user text is never FTS syntax
        hits = "(SELECT incident_id AS hit, rank FROM incident_text WHERE incident_text MATCH ?)"
        joined = f"incidents JOIN {hits} ON hit = id"
        return self._incidents("1=1", [query], session_id, wall, ts, limit, joined, "rank, wall DESC")

    def _incidents(
        self,
        cond: str,
        args: list[Any],
        session_id: int | None,
        wall: tuple[float, float] | None,
        ts: tuple[float, float] | None,
        limit: int,
        table: str = "incidents",
        order: str = "wall DESC",
    ) -> list[IncidentRow]:
        conds, args = [cond], list(args)
        if session_id is not None:
            conds.append("session_id=?")
            args.append(session_id)
        for column, span in (("wall", wall), ("ts_start", ts)):
            if span is not None:
                conds.append(f"{column} BETWEEN ? AND ?")
                args += span
        where = " AND ".join(conds)
        sql = f"SELECT incidents.* FROM {table} WHERE {where} ORDER BY {order}, id LIMIT ?"  # noqa: S608
        with self._lock:
            rows = self._db.execute(sql, [*args, limit]).fetchall()
        return [IncidentRow(**dict(r)) for r in rows]

    def alerts(
        self, *, incident_id: str | None = None, delivery: Delivery | None = None, limit: int = 200
    ) -> list[AlertRow]:
        """Newest first."""
        conds, args = ["1=1"], []
        for column, value in (("incident_id", incident_id), ("delivery", delivery)):
            if value is not None:
                conds.append(f"{column}=?")
                args.append(value)
        sql = f"SELECT * FROM alerts WHERE {' AND '.join(conds)} ORDER BY created DESC, id DESC LIMIT ?"  # noqa: S608
        with self._lock:
            rows = self._db.execute(sql, [*args, limit]).fetchall()
        return [AlertRow(**dict(r)) for r in rows]

    def observations(self, session_id: int, start: float, end: float) -> list[ObservationRow]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM observations WHERE session_id=? AND ts BETWEEN ? AND ? ORDER BY ts, id",
                (session_id, start, end),
            ).fetchall()
        return [ObservationRow(**dict(r)) for r in rows]
