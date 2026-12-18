"""Turns tracks and fall candidates into a timeline: who came and went, posture, falls, recoveries.

Two separate state machines, because they answer different questions:

  posture (per person)    unknown -> upright <-> low
  outcome (per incident)  down -> recovered
                          down <-> lost sight

Posture comes from box shape, so it only says "upright" or "low". It cannot tell sitting from
standing, and nothing here claims to. Whether a fall was real is a third question, answered by the
reasoner and stored as the incident's verification.

A "person" is a continuity number, not an identity: when a track breaks, a new track that appears in
the same place within seconds continues it. Someone else stepping into that exact spot would be
mistaken for the same person.
"""

from __future__ import annotations

import enum
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from oculyx.core.types import EventCandidate, Track

Box = tuple[float, float, float, float]


class Posture(enum.StrEnum):
    UNKNOWN = "unknown"
    UPRIGHT = "upright"
    LOW = "low"


class Outcome(enum.StrEnum):
    DOWN = "down"
    RECOVERED = "recovered"
    LOST = "lost"  # not visible any more: they may have left, or the detector may be missing them


class Kind(enum.StrEnum):
    ENTERED = "entered"
    LEFT = "left"
    UPRIGHT = "upright"
    LOW = "low"
    FALL = "fall"
    RECOVERED = "recovered"
    LOST = "lost"
    SEEN_AGAIN = "seen_again"


@dataclass(frozen=True)
class Observation:
    ts: float
    kind: Kind
    person: int
    text: str
    incident_id: str | None = None


@dataclass
class Incident:
    incident_id: str
    person: int
    candidate: EventCandidate
    outcome: Outcome = Outcome.DOWN
    outcome_ts: float | None = None
    last_seen_ts: float = 0.0


@dataclass(frozen=True)
class MonitorConfig:
    upright_aspect: float = 0.9  # width/height at or below this looks upright (same as the fall rule)
    low_aspect: float = 1.1  # width/height at or above this looks low
    low_hold_s: float = 0.5
    upright_hold_s: float = 1.0
    recovered_height: float = 0.6  # of the height before the fall; sitting up on the floor is shorter
    handover_s: float = 5.0  # how long a lost person can be continued by a new track nearby
    incident_handover_s: float = 60.0  # longer after a fall: detectors often miss people on the floor
    lost_after_s: float = 5.0


@dataclass
class _Person:
    number: int
    track_id: int
    box: Box
    last_ts: float
    posture: Posture = Posture.UNKNOWN
    shape: Posture = Posture.UNKNOWN  # what the box looks like right now, before the hold time
    shape_since: float = 0.0
    incident: Incident | None = field(default=None)


@dataclass(frozen=True)
class Update:
    observations: list[Observation]
    opened: list[Incident]  # new incidents: these need evidence and a verdict
    changed: list[Incident]  # existing incidents whose outcome changed


class SceneMonitor:
    """One camera's timeline. Feed it every analysed frame, including those without people."""

    def __init__(self, config: MonitorConfig | None = None) -> None:
        self.cfg = config or MonitorConfig()
        self._people: dict[int, _Person] = {}
        self._next = 1

    def update(self, ts: float, tracks: Sequence[Track], candidates: Sequence[EventCandidate]) -> Update:
        out = Update([], [], [])
        visible = {t.track_id for t in tracks}
        by_track = {p.track_id: p for p in self._people.values()}
        for t in tracks:
            person = by_track.get(t.track_id) or self._continue_or_create(ts, t, visible, out)
            person.track_id, person.box, person.last_ts = t.track_id, t.detection.box, ts
            by_track[t.track_id] = person
            self._seen(ts, person, out)
            self._posture(ts, person, out)
        for cand in candidates:
            self._open_incident(cand, by_track, out)
        self._expire(ts, out)
        return out

    def open_incidents(self) -> list[Incident]:
        """Incidents still open, so their last sighting can be saved."""
        return [p.incident for p in self._people.values() if p.incident is not None]

    def tracks_down(self) -> set[int]:
        """Track ids of people currently down, for drawing."""
        return {p.track_id for p in self._people.values() if p.incident is not None}

    # ---- people

    def _continue_or_create(self, ts: float, t: Track, visible: set[int], out: Update) -> _Person:
        missing = [p for p in self._people.values() if p.track_id not in visible and p.last_ts < ts]
        near = [(d, p) for p in missing if (d := _gap(p.box, t.detection.box)) <= 1.0]
        if near:
            return min(near, key=lambda x: x[0])[1]
        person = _Person(self._next, t.track_id, t.detection.box, ts, shape_since=ts)
        self._next += 1
        self._people[person.number] = person
        out.observations.append(
            Observation(ts, Kind.ENTERED, person.number, f"Person {person.number} came into view")
        )
        return person

    def _seen(self, ts: float, p: _Person, out: Update) -> None:
        inc = p.incident
        if inc is None:
            return
        inc.last_seen_ts = ts
        if inc.outcome is Outcome.LOST:
            inc.outcome, inc.outcome_ts = Outcome.DOWN, None
            p.shape, p.shape_since = Posture.UNKNOWN, ts  # judge posture afresh after the gap
            text = f"Person {p.number} is visible again"
            out.observations.append(Observation(ts, Kind.SEEN_AGAIN, p.number, text, inc.incident_id))
            out.changed.append(inc)

    def _expire(self, ts: float, out: Update) -> None:
        for p in list(self._people.values()):
            gone = ts - p.last_ts
            inc = p.incident
            if inc is not None:
                if inc.outcome is Outcome.DOWN and gone > self.cfg.lost_after_s:
                    inc.outcome, inc.outcome_ts = Outcome.LOST, p.last_ts
                    text = f"Lost sight of person {p.number} while they were down"
                    out.observations.append(
                        Observation(p.last_ts, Kind.LOST, p.number, text, inc.incident_id)
                    )
                    out.changed.append(inc)
                if gone > self.cfg.incident_handover_s:
                    del self._people[p.number]
            elif gone > self.cfg.handover_s:
                del self._people[p.number]
                text = f"Person {p.number} was no longer visible"
                out.observations.append(Observation(p.last_ts, Kind.LEFT, p.number, text))

    # ---- posture and recovery

    def _posture(self, ts: float, p: _Person, out: Update) -> None:
        cfg = self.cfg
        w, h = p.box[2] - p.box[0], p.box[3] - p.box[1]
        aspect = w / max(h, 1e-6)
        shape = Posture.UNKNOWN
        if aspect >= cfg.low_aspect:
            shape = Posture.LOW
        elif aspect <= cfg.upright_aspect and h >= self._required_height(p):
            shape = Posture.UPRIGHT
        if shape is not p.shape:
            p.shape, p.shape_since = shape, ts
        hold = cfg.upright_hold_s if shape is Posture.UPRIGHT else cfg.low_hold_s
        if shape is Posture.UNKNOWN or ts - p.shape_since < hold:
            return
        inc = p.incident
        if shape is Posture.UPRIGHT and inc is not None:
            inc.outcome, inc.outcome_ts = Outcome.RECOVERED, p.shape_since
            p.incident, p.posture = None, shape
            text = f"Person {p.number} was upright again"
            out.observations.append(
                Observation(p.shape_since, Kind.RECOVERED, p.number, text, inc.incident_id)
            )
            out.changed.append(inc)
        elif shape is not p.posture:
            first, p.posture = p.posture is Posture.UNKNOWN, shape
            if shape is Posture.LOW:
                text = f"Person {p.number} was low or lying down"
                out.observations.append(Observation(p.shape_since, Kind.LOW, p.number, text))
            elif not first:
                text = f"Person {p.number} was upright"
                out.observations.append(Observation(p.shape_since, Kind.UPRIGHT, p.number, text))

    def _required_height(self, p: _Person) -> float:
        if p.incident is None:
            return 0.0
        return self.cfg.recovered_height * float(p.incident.candidate.evidence.get("upright_height_px", 0.0))

    # ---- incidents

    def _open_incident(self, cand: EventCandidate, by_track: dict[int, _Person], out: Update) -> None:
        person = next((by_track[t] for t in cand.track_ids if t in by_track), None)
        if person is None or person.incident is not None:
            return  # already down: a second trigger for the same person is not a second incident
        inc = Incident(uuid.uuid4().hex[:12], person.number, cand, last_seen_ts=cand.ts_detect)
        person.incident, person.posture = inc, Posture.LOW
        text = f"Person {person.number} appeared to fall"
        out.observations.append(Observation(cand.ts_start, Kind.FALL, person.number, text, inc.incident_id))
        out.opened.append(inc)


def _gap(a: Box, b: Box) -> float:
    """Centre distance as a fraction of the larger box's longest side."""
    dx = (a[0] + a[2] - b[0] - b[2]) / 2
    dy = (a[1] + a[3] - b[1] - b[3]) / 2
    size = max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1], 1e-6)
    return math.hypot(dx, dy) / size
