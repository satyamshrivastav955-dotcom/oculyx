"""Decides when someone should be told about an incident. Pure: no clock, network or database.

`next_alert` looks at one incident and the alerts already raised for it, and returns the one that is due
now, if any. The order of events for a real fall:

  fall        as soon as the vision model has answered, or after a short wait without it
  still_down  again while the person has not got up and nobody has responded
  recovered   they were upright again
  corrected   it turned out not to be a fall, so whoever was alerted can relax

A fall the vision model rejects raises nothing; it stays on the dashboard. A fall it cannot judge does
raise an alert, because a broken model must not silence a real fall.
"""

from __future__ import annotations

import datetime as dt
import enum
from collections.abc import Sequence
from dataclasses import dataclass

from oculyx.core.config import AlertsConfig
from oculyx.core.types import Severity
from oculyx.memory.store import AlertRow, IncidentRow, Verification

MAX_AGE_S = 3600.0  # a fall older than this is history, not an alert
STALE_S = 15.0  # not seen for this long: say when they were last seen, not that they "are" down


class Kind(enum.StrEnum):
    FALL = "fall"
    STILL_DOWN = "still_down"
    RECOVERED = "recovered"
    CORRECTED = "corrected"
    # About the monitor itself, raised by whoever runs it.
    CAMERA_LOST = "camera_lost"
    CAMERA_BACK = "camera_back"
    POOR_VIEW = "poor_view"
    TOO_SLOW = "too_slow"
    LOW_BATTERY = "low_battery"
    LOW_DISK = "low_disk"
    MONITOR_FAILED = "monitor_failed"
    TEST = "test"


@dataclass(frozen=True)
class Alert:
    kind: Kind
    severity: Severity
    title: str
    body: str


def next_alert(
    incident: IncidentRow, sent: Sequence[AlertRow], now: float, cfg: AlertsConfig
) -> Alert | None:
    fall = next((a for a in sent if a.kind == Kind.FALL), None)
    if fall is None:
        return _first(incident, now, cfg)
    kinds = [a.kind for a in sent]
    if Kind.CORRECTED in kinds:
        return None
    if incident.dismissed:
        return _corrected(incident)
    up_at = incident.wall_at(incident.outcome_ts) if incident.outcome_ts is not None else None
    if incident.outcome == "recovered":
        known = Kind.RECOVERED in kinds or (up_at is not None and up_at <= fall.created)
        return None if known else _recovered(incident)
    seen = bool(incident.review) or any(a.acknowledged is not None for a in sent)
    reminders = kinds.count(Kind.STILL_DOWN)
    due = reminders < len(cfg.remind_after_s) and now - fall.created >= cfg.remind_after_s[reminders]
    return _still_down(incident, now) if due and not seen else None


def _first(i: IncidentRow, now: float, cfg: AlertsConfig) -> Alert | None:
    waited = now - i.wall_at(i.ts_detect)
    if i.review or i.dismissed or waited > MAX_AGE_S:
        return None
    if i.verification == Verification.PENDING and waited < cfg.wait_for_verdict_s:
        return None
    sure = i.verification == Verification.CONFIRMED
    title = "Likely fall" if sure else "Possible fall"
    said = f"Someone {'fell' if sure else 'may have fallen'} at {clock(i.wall)}"
    checked = {
        Verification.CONFIRMED: "The vision model agrees that it looks like a fall.",
        Verification.PENDING: "The vision model has not finished checking it.",
    }.get(Verification(i.verification), "The vision model could not check it.")
    if i.outcome == "recovered" and i.outcome_ts is not None:
        up = f"{said} and was upright again after {span(i.outcome_ts - i.ts_start)}. {checked}"
        return Alert(Kind.FALL, Severity.NOTICE, f"{title}, now upright", up)
    state = "then went out of view" if i.outcome == "lost" else "is still down"
    return Alert(
        Kind.FALL, Severity.CRITICAL if sure else Severity.WARNING, title, f"{said} and {state}. {checked}"
    )


def _still_down(i: IncidentRow, now: float) -> Alert:
    last_seen = i.wall_at(i.last_seen_ts)
    who = f"The person who may have fallen at {clock(i.wall)}"
    if i.outcome == "lost":
        body = f"{who} has not been visible since {clock(last_seen)}."
    elif now - last_seen > STALE_S:
        body = f"{who} was still down when last seen at {clock(last_seen)}."
    else:
        body = f"{who} has been down for {span(now - i.wall)}."
    return Alert(
        Kind.STILL_DOWN, Severity.CRITICAL, "Still not up", f"{body} Nobody has responded to the alert yet."
    )


def _recovered(i: IncidentRow) -> Alert:
    after = span((i.outcome_ts or i.last_seen_ts) - i.ts_start)
    body = f"The person who may have fallen at {clock(i.wall)} was upright again after {after}."
    return Alert(Kind.RECOVERED, Severity.INFO, "Upright again", body)


def _corrected(i: IncidentRow) -> Alert:
    who = "Someone marked" if i.review else "The vision model has now judged"
    body = f"{who} the event at {clock(i.wall)} as not a fall."
    return Alert(Kind.CORRECTED, Severity.INFO, "Not a fall", body)


def clock(wall: float) -> str:
    return dt.datetime.fromtimestamp(wall).strftime("%H:%M")


def span(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} seconds"
    minutes = round(seconds / 60)
    return f"{minutes} minute{'s' if minutes != 1 else ''}"
