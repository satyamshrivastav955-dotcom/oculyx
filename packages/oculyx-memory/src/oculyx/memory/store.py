"""SQLite event store: the durable record of what was watched, what happened and what was decided.

Every incident is written the moment it is suspected, as `pending`, and updated later. A crash can
therefore lose a verdict but not an incident. Times are stored twice: `ts` is seconds into the
session, `wall` is Unix time. For a recorded file, wall time is when it was analysed.
"""

from __future__ import annotations

import enum
import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = 1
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
  review TEXT NOT NULL DEFAULT ''
);
CREATE INDEX incidents_wall ON incidents(wall);
CREATE TABLE observations (
  id INTEGER PRIMARY KEY,
  session_id INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  ts REAL NOT NULL, kind TEXT NOT NULL, person INTEGER NOT NULL, text TEXT NOT NULL, incident_id TEXT
);
CREATE INDEX observations_time ON observations(session_id, ts);
CREATE VIRTUAL TABLE incident_text USING fts5(incident_id UNINDEXED, body, tokenize='porter unicode61');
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

    @property
    def dismissed(self) -> bool:
        """A person's review always outranks the vision model."""
        if self.review:
            return self.review == "false_alarm"
        return self.verification == Verification.REJECTED


@dataclass(frozen=True)
class ObservationRow:
    id: int
    session_id: int
    ts: float
    kind: str
    person: int
    text: str
    incident_id: str | None


class EventStore:
    """Safe to share between threads. Other processes can read while one monitors (WAL)."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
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
            raise RuntimeError(f"{path} has schema {version}; this version needs {SCHEMA_VERSION}")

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
        self, incident_id: str, verification: Verification, description: str, model: str, note: str
    ) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE incidents SET verification=?, description=?, model=?, note=? WHERE id=?",
                (verification, description, model, note, incident_id),
            )
            self._db.execute("DELETE FROM incident_text WHERE incident_id=?", (incident_id,))
            self._db.execute("INSERT INTO incident_text VALUES (?,?)", (incident_id, description))

    def set_evidence(self, incident_id: str, keyframe: str | None, clip: str | None) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE incidents SET keyframe=?, clip=? WHERE id=?", (keyframe, clip, incident_id)
            )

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

    def purge(self, before: float, evidence_root: Path) -> int:
        """Retention: forget finished sessions that ended before `before`, with their pictures and clips."""
        with self._lock:
            old = [
                r[0]
                for r in self._db.execute(
                    "SELECT id FROM sessions WHERE status!='running' AND started + watched_s < ?", (before,)
                )
            ]
            for sid in old:
                for r in self.incidents(session_id=sid):
                    # Files first: if one cannot be deleted, its row survives and the next purge retries.
                    for name in (r.keyframe, r.clip):
                        if name:
                            (evidence_root / name).unlink(missing_ok=True)
                with self._db:
                    self._db.execute(
                        "DELETE FROM incident_text WHERE incident_id IN"
                        " (SELECT id FROM incidents WHERE session_id=?)",
                        (sid,),
                    )
                    self._db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            return len(old)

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
        """Incidents whose description contains any of the words (stemmed), newest first."""
        words = re.findall(r"\w+", text.lower())
        if not words:
            return []
        query = " OR ".join(f'"{w}"' for w in words)  # quoted: user text is never FTS syntax
        cond = "id IN (SELECT incident_id FROM incident_text WHERE incident_text MATCH ?)"
        return self._incidents(cond, [query], session_id, wall, ts, limit)

    def _incidents(self, cond, args, session_id, wall, ts, limit) -> list[IncidentRow]:
        conds, args = [cond], list(args)
        if session_id is not None:
            conds.append("session_id=?")
            args.append(session_id)
        for column, span in (("wall", wall), ("ts_start", ts)):
            if span is not None:
                conds.append(f"{column} BETWEEN ? AND ?")
                args += span
        sql = f"SELECT * FROM incidents WHERE {' AND '.join(conds)} ORDER BY wall DESC, id LIMIT ?"  # noqa: S608
        with self._lock:
            rows = self._db.execute(sql, [*args, limit]).fetchall()
        return [IncidentRow(**dict(r)) for r in rows]

    def observations(self, session_id: int, start: float, end: float) -> list[ObservationRow]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM observations WHERE session_id=? AND ts BETWEEN ? AND ? ORDER BY ts, id",
                (session_id, start, end),
            ).fetchall()
        return [ObservationRow(**dict(r)) for r in rows]
