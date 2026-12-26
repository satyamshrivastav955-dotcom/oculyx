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

A person can have several open incidents. Someone on the floor often triggers again while trying to get up,
which is the same fall. But someone who lay down on a bed, which was judged harmless, can still fall out of
it, so a false alarm never stands in the way of a later fall. The same holds while the first is still being
checked: what another rule reports meanwhile is kept, and gets a check of its own if the first is dismissed.
"""

from __future__ import annotations

import enum
import math
import uuid
from collections.abc import Callable, Sequence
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
    head_up: float = 0.3  # of that height: how far the head must have come up since the fall was noticed
    handover_s: float = 5.0  # how long a lost person can be continued by a new track nearby
    incident_handover_s: float = 60.0  # longer after a fall: detectors often miss people on the floor
    lost_after_s: float = 5.0
    same_fall_s: float = 300.0  # a trigger this soon after an open incident began belongs to it
    keep_s: float = 5.0  # and for so long it can still become an incident; its pictures are kept for 8 s


@dataclass
class _Person:
    number: int
    track_id: int
    box: Box
    last_ts: float
    posture: Posture = Posture.UNKNOWN
    shape: Posture = Posture.UNKNOWN  # what the box looks like right now, before the hold time
    shape_since: float = 0.0
    incidents: list[Incident] = field(default_factory=list)  # open: not seen upright since


@dataclass(frozen=True)
class Update:
    observations: list[Observation]
    opened: list[Incident]  # new incidents: these need evidence and a verdict
    changed: list[Incident]  # existing incidents whose outcome changed


class SceneMonitor:
    """One camera's timeline. Feed it every analysed frame, including those without people. `dismissed`
    says whether an incident has been judged a false alarm by now."""

    def __init__(
        self, config: MonitorConfig | None = None, dismissed: Callable[[str], bool] = lambda _: False
    ) -> None:
        self.cfg = config or MonitorConfig()
        self._dismissed = dismissed
        self._people: dict[int, _Person] = {}
        self._kept: list[tuple[Incident, _Person, EventCandidate]] = []  # taken for the same fall so far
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
        self._kept = [k for k in self._kept if ts - k[2].ts_detect <= self.cfg.keep_s]
        for kept in [k for k in self._kept if self._dismissed(k[0].incident_id)]:
            self._kept.remove(kept)
            self._report(kept[1], kept[2], out)
        for cand in candidates:
            for person in [by_track[t] for t in cand.track_ids if t in by_track][:1]:
                self._report(person, cand, out)
        self._expire(ts, out)
        return out

    def open_incidents(self) -> list[Incident]:
        """Incidents still open, so their last sighting can be saved."""
        return [i for p in self._people.values() for i in p.incidents]

    def tracks_down(self) -> set[int]:
        """Track ids of people currently down, for drawing."""
        return {p.track_id for p in self._people.values() if p.incidents}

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
        for inc in p.incidents:
            inc.last_seen_ts = ts
        if any(i.outcome is Outcome.LOST for i in p.incidents):
            p.shape, p.shape_since = Posture.UNKNOWN, ts  # judge posture afresh after the gap
            self._now(p, Outcome.DOWN, ts, Kind.SEEN_AGAIN, f"Person {p.number} is visible again", out)

    def _now(self, p: _Person, outcome: Outcome, ts: float, kind: Kind, text: str, out: Update) -> None:
        """What is true of a person is true of all their open incidents. The timeline says it once."""
        for inc in p.incidents:
            inc.outcome, inc.outcome_ts = outcome, None if outcome is Outcome.DOWN else ts
        out.changed.extend(p.incidents)
        out.observations.append(Observation(ts, kind, p.number, text, p.incidents[-1].incident_id))

    def _expire(self, ts: float, out: Update) -> None:
        for p in list(self._people.values()):
            gone = ts - p.last_ts
            if p.incidents:
                if gone > self.cfg.lost_after_s and any(i.outcome is Outcome.DOWN for i in p.incidents):
                    text = f"Lost sight of person {p.number} while they were down"
                    self._now(p, Outcome.LOST, p.last_ts, Kind.LOST, text, out)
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
        elif aspect <= cfg.upright_aspect and h >= self._required_height(p) and self._head_is_up(p):
            shape = Posture.UPRIGHT
        if shape is not p.shape:
            p.shape, p.shape_since = shape, ts
        hold = cfg.upright_hold_s if shape is Posture.UPRIGHT else cfg.low_hold_s
        if shape is Posture.UNKNOWN or ts - p.shape_since < hold:
            return
        if shape is Posture.UPRIGHT and p.incidents:
            text = f"Person {p.number} was upright again"
            self._now(p, Outcome.RECOVERED, p.shape_since, Kind.RECOVERED, text, out)
            p.incidents, p.posture = [], shape
        elif shape is not p.posture:
            first, p.posture = p.posture is Posture.UNKNOWN, shape
            if shape is Posture.LOW:
                text = f"Person {p.number} was low or lying down"
                out.observations.append(Observation(p.shape_since, Kind.LOW, p.number, text))
            elif not first:
                text = f"Person {p.number} was upright"
                out.observations.append(Observation(p.shape_since, Kind.UPRIGHT, p.number, text))

    def _required_height(self, p: _Person) -> float:
        before = (float(i.candidate.evidence.get("upright_height_px", 0.0)) for i in p.incidents)
        return self.cfg.recovered_height * max(before, default=0.0)

    def _head_is_up(self, p: _Person) -> bool:
        """Someone who lies lengthwise in the picture has the outline of someone standing. Taking that for
        "upright again" would be a false all-clear, so their head must have come up as well."""
        for i in p.incidents:
            evidence = i.candidate.evidence
            head, height = evidence.get("head_y"), float(evidence.get("upright_height_px", 0.0))
            if head is not None and p.box[1] > float(head) - self.cfg.head_up * height:
                return False
        return True

    # ---- incidents

    def _report(self, person: _Person, cand: EventCandidate, out: Update) -> None:
        if same := next((i for i in person.incidents if self._same_fall(i, cand)), None):
            self._kept.append((same, person, cand))
            return
        inc = Incident(uuid.uuid4().hex[:12], person.number, cand, last_seen_ts=person.last_ts)
        person.incidents.append(inc)
        person.posture = Posture.LOW
        person.shape, person.shape_since = Posture.UNKNOWN, person.last_ts  # standing before does not count
        text = f"Person {person.number} appeared to fall"
        out.observations.append(Observation(cand.ts_start, Kind.FALL, person.number, text, inc.incident_id))
        out.opened.append(inc)

    def _same_fall(self, inc: Incident, cand: EventCandidate) -> bool:
        soon = cand.ts_detect - inc.candidate.ts_detect < self.cfg.same_fall_s
        return soon and not self._dismissed(inc.incident_id)


def _gap(a: Box, b: Box) -> float:
    """Centre distance as a fraction of the larger box's longest side."""
    dx = (a[0] + a[2] - b[0] - b[2]) / 2
    dy = (a[1] + a[3] - b[1] - b[3]) / 2
    size = max(a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1], 1e-6)
    return math.hypot(dx, dy) / size
