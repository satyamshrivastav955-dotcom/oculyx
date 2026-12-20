"""Answers questions about stored incidents.

No language model is involved. A question is matched to one of a few intents plus a time filter, and
the answer is assembled from database rows, each cited by time and incident id. That limits the
phrasings it understands, but it cannot state an event that was not recorded. When nothing is found
it says nothing was *recorded*, which is not the same as nothing happened.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from oculyx.memory.store import EventStore, IncidentRow, SessionRow, Verification

CONTEXT_S = 60.0  # how far before and after an incident counts as its context
NEAR_S = 60.0  # "around 14:05" means within a minute; video positions use NEAR_VIDEO_S
NEAR_VIDEO_S = 10.0
DAY_S = 86400.0

_UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hour": 3600}
_UNITS |= {"day": 86400, "week": 604800}
_LAST = re.compile(r"\b(?:last|past)\s+(\d+)?\s*(second|sec|minute|min|hour|day|week)s?\b")
_CLOCK = re.compile(r"\b(\d{1,3}):(\d{2})(?::(\d{2}))?(?:\s*([ap])\.?m\b\.?)?|\b(\d{1,2})\s*([ap])\.?m\b\.?")
_SECONDS = re.compile(r"\b(?:at|around|near)\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b")
_STOP = set(
    "a an the did do does was were is are any anyone anybody someone somebody person people there in on at "
    "of to for me show find search incident incidents event events what when where who which happened "
    "happen fall falls fell fallen falling recently around near today yesterday last past with and or his "
    "her their it that this please list all have has had been be".split()
)


@dataclass(frozen=True)
class Scope:
    """Which incidents a question is about."""

    label: str = "all recordings"
    wall: tuple[float, float] | None = None
    ts: tuple[float, float] | None = None
    session_id: int | None = None


@dataclass(frozen=True)
class Answer:
    text: str
    incidents: list[IncidentRow] = field(default_factory=list)


def stamp(session: SessionRow, ts: float) -> str:
    """Clock time for a camera, position in the video for a file."""
    if session.live:
        return dt.datetime.fromtimestamp(session.started + ts).strftime("%Y-%m-%d %H:%M:%S")
    minutes, seconds = divmod(max(ts, 0.0), 60)
    return f"{int(minutes):02d}:{seconds:04.1f} in {session.source}"


def span(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} seconds"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s"


def parse_scope(question: str, sessions: list[SessionRow], now: float) -> Scope:
    q = question.lower()
    if m := _LAST.search(q):
        n = int(m[1] or 1)
        return Scope(f"the last {n} {m[2]}{'s' if n > 1 else ''}", (now - n * _UNITS[m[2]], now))
    today = dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    day = today
    if "yesterday" in q:
        day = (today - dt.timedelta(days=1)).replace(hour=0)
    latest = sessions[0] if sessions else None

    if m := _SECONDS.search(q):
        if latest and not latest.live:
            return _video_scope(latest, float(m[1]))
    if m := _CLOCK.search(q):
        ampm = m[4] or m[6]
        a, b, c = int(m[1] or m[5]), int(m[2] or 0), int(m[3] or 0)
        on_a_day = ampm or "yesterday" in q or "today" in q
        if latest and not latest.live and not on_a_day:
            return _video_scope(latest, a * 3600 + b * 60 + c if m[3] else a * 60 + b)
        if ampm:
            a = a % 12 + (12 if ampm == "p" else 0)
        if a < 24 and b < 60 and c < 60:
            at = day.replace(hour=a, minute=b, second=c)
            if at.timestamp() > now:
                at -= dt.timedelta(days=1)
            t = at.timestamp()
            return Scope(f"the minutes around {at:%Y-%m-%d %H:%M}", (t - NEAR_S, t + NEAR_S))
    if "yesterday" in q:
        return Scope("yesterday", (day.timestamp(), today.timestamp()))
    if "today" in q:
        return Scope("today", (today.timestamp(), now))
    if "recent" in q:
        return Scope("the last 24 hours", (now - DAY_S, now))
    return Scope()


def _video_scope(session: SessionRow, at: float) -> Scope:
    label = f"the moments around {stamp(session, at)}"
    return Scope(label, None, (max(0.0, at - NEAR_VIDEO_S), at + NEAR_VIDEO_S), session.id)


def verdict(r: IncidentRow) -> str:
    if r.review:
        return "you marked it as a " + ("real fall" if r.review == "real" else "false alarm")
    return {
        Verification.CONFIRMED: "the vision model agreed it was a fall",
        Verification.REJECTED: "the vision model judged it was not a fall",
        Verification.PENDING: "not checked by the vision model yet",
    }.get(Verification(r.verification), f"unconfirmed ({r.note or 'no clear verdict'})")


def outcome(r: IncidentRow) -> str:
    down = r.last_seen_ts - r.ts_start
    if r.outcome == "recovered" and r.outcome_ts is not None:
        return f"upright again after {span(r.outcome_ts - r.ts_start)}"
    if r.outcome == "lost":
        return f"still down when last seen, {span(down)} after the fall began; then lost from view"
    return f"still down when last seen, {span(down)} after the fall began"


def summary(store: EventStore, r: IncidentRow) -> str:
    session = store.session(r.session_id)
    said = f' Model description: "{r.description}"' if r.description else ""
    return (
        f"[{r.id}] {stamp(session, r.ts_start)}: person {r.person} appeared to fall; "
        f"{verdict(r)}; {outcome(r)}.{said}"
    )


def ask(store: EventStore, question: str, now: float) -> Answer:
    q = question.lower()
    sessions = store.sessions()
    if not sessions:
        return Answer("Nothing has been monitored yet, so there is nothing to search.")
    scope = parse_scope(question, sessions, now)
    where: dict[str, Any] = {"wall": scope.wall, "ts": scope.ts, "session_id": scope.session_id}
    found = store.incidents(**where)
    wants_rejected = bool(re.search(r"\b(reject\w*|dismiss\w*|false alarms?|not a fall)\b", q))
    rejected = [r for r in found if r.dismissed]
    kept = rejected if wants_rejected else [r for r in found if not r.dismissed]
    if not kept:
        return _nothing(scope, sessions, rejected, wants_rejected)

    if re.search(r"\bhow long\b", q):
        return _about_one(store, kept, lambda r: f"The person was {outcome(r)}.")
    if re.search(r"\b(before|led up|leading up)\b", q):
        return _about_one(store, kept, lambda r: _context(store, r, before=True))
    if re.search(
        r"\b(g[eo]t|gets|stand|stood|back) (back )?up\b|\brecover|\bstill (down|on)\b|\bok(ay)?\b", q
    ):
        return _about_one(store, kept, _recovered)
    if re.search(r"\b(after|afterwards|next|then)\b", q):
        return _about_one(store, kept, lambda r: _context(store, r, before=False))

    words = [w for w in re.findall(r"[a-z]+", q) if w not in _STOP and len(w) > 2 and w not in _UNITS]
    if words and not re.search(r"\b(did|any|how many|list|when)\b", q) and not wants_rejected:
        ids = {r.id for r in kept}
        hits = [r for r in store.search(" ".join(words), **where) if r.id in ids]
        if hits:
            return _listing(store, hits, f"matching {', '.join(words)} ({scope.label})")
        if scope == Scope():
            return Answer(f"No recorded incident description mentions {', '.join(words)}.")
    return _listing(store, kept, f"({scope.label})", len(rejected) if not wants_rejected else 0)


def _nothing(
    scope: Scope, sessions: list[SessionRow], rejected: list[IncidentRow], wants_rejected: bool
) -> Answer:
    if scope.wall and not any(
        s.started <= scope.wall[1] and s.started + s.watched_s >= scope.wall[0] for s in sessions
    ):
        return Answer(f"Nothing was being monitored during {scope.label}, so I cannot say.")
    what = "false alarms" if wants_rejected else "falls"
    text = f"No {what} were recorded ({scope.label}). A fall the detector missed would not appear here."
    if rejected:
        text += (
            f" {len(rejected)} possible fall(s) were dismissed as false alarms."
            " Ask for false alarms to see them."
        )
    return Answer(text)


def _listing(store: EventStore, rows: list[IncidentRow], where: str, rejected: int = 0) -> Answer:
    head = f"{len(rows)} possible fall{'s' if len(rows) != 1 else ''} {where}:"
    lines = [head, *(f"- {summary(store, r)}" for r in rows[:20])]
    if len(rows) > 20:
        lines.append(f"(showing the 20 newest of {len(rows)})")
    if rejected:
        lines.append(f"{rejected} more were dismissed as false alarms.")
    return Answer("\n".join(lines), rows[:20])


def _about_one(store: EventStore, rows: list[IncidentRow], say: Callable[[IncidentRow], str]) -> Answer:
    r = rows[0]
    note = f"(Most recent of {len(rows)} matching incidents.)\n" if len(rows) > 1 else ""
    return Answer(f"{note}{say(r)}\n- {summary(store, r)}", [r])


def _recovered(r: IncidentRow) -> str:
    if r.outcome == "recovered":
        return f"Yes, the person was {outcome(r)}."
    if r.outcome == "lost":
        return "Unknown. They were down and then no longer visible."
    return "Not while they were being watched."


def _context(store: EventStore, r: IncidentRow, before: bool) -> str:
    session = store.session(r.session_id)
    lo, hi = (r.ts_start - CONTEXT_S, r.ts_start) if before else (r.ts_start, r.ts_start + CONTEXT_S)
    if not before and r.outcome_ts is not None:
        hi = max(hi, r.outcome_ts)
    rows = store.observations(r.session_id, lo, hi)
    rows = [o for o in rows if not (o.kind == "fall" and o.incident_id == r.id)]
    side = "before" if before else "after"
    if not rows:
        return f"Nothing else was recorded in the {CONTEXT_S:.0f} seconds {side} the fall."
    lines = [f"  {stamp(session, o.ts)}: {o.text}" for o in rows]
    return f"Recorded {side} the fall:\n" + "\n".join(lines)
