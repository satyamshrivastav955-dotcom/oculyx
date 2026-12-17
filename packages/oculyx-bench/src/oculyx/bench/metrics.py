"""Event-level metrics.

Matching rule: a prediction is a true positive if it has the same label as an unmatched
ground-truth event and its alert time falls inside [start - tolerance, end + tolerance].
Matching is one-to-one and greedy in time order, so a second alert for the same event
counts as a false positive. That is deliberate: alert spam is what users turn systems off for.

`fp_per_camera_day` scales the false alerts to a day of footage from one camera. It is
only as meaningful as the footage is representative; clips cut around events overstate
the event rate and understate quiet hours. Reports must say which footage was used.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from dataclasses import dataclass

from oculyx.bench.schema import ClipRecord, LabelledEvent, Prediction

SECONDS_PER_DAY = 86400.0


@dataclass(frozen=True)
class ClipOutcome:
    clip: ClipRecord
    predictions: tuple[Prediction, ...]


@dataclass(frozen=True)
class Match:
    event: LabelledEvent
    prediction: Prediction

    @property
    def delay_s(self) -> float:
        return self.prediction.alert_time_s - self.event.start_s


def match_clip(
    events: Iterable[LabelledEvent], predictions: Iterable[Prediction], tolerance_s: float
) -> tuple[list[Match], list[Prediction], list[LabelledEvent]]:
    unmatched = list(events)
    matches: list[Match] = []
    false_positives: list[Prediction] = []
    for pred in sorted(predictions, key=lambda p: p.alert_time_s):
        hit = next(
            (
                ev
                for ev in unmatched
                if ev.label == pred.label
                and ev.start_s - tolerance_s <= pred.alert_time_s <= ev.end_s + tolerance_s
            ),
            None,
        )
        if hit is None:
            false_positives.append(pred)
        else:
            unmatched.remove(hit)
            matches.append(Match(hit, pred))
    return matches, false_positives, unmatched


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def _f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[idx]


def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion k/n. Better than the normal approximation at the
    small counts this project works with (tens of events)."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _summary(tp: int, fp: int, fn: int, delays: list[float], footage_s: float) -> dict:
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    out = {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "precision_ci95": wilson_interval(tp, tp + fp),
        "recall_ci95": wilson_interval(tp, tp + fn),
        "f1": _f1(precision, recall),
        "fp_per_camera_day": fp / (footage_s / SECONDS_PER_DAY) if footage_s > 0 else None,
        "alert_delay_median_s": statistics.median(delays) if delays else None,
        "alert_delay_p95_s": _percentile(delays, 0.95) if delays else None,
    }
    return out


def compute_metrics(outcomes: Iterable[ClipOutcome], tolerance_s: float = 2.0) -> dict:
    """Overall and per-label metrics. `alert_delay_*` is alert time minus event start (media clock)."""
    totals: dict[str, dict] = {}
    footage_s = 0.0
    n_clips = 0
    for outcome in outcomes:
        n_clips += 1
        footage_s += outcome.clip.duration_s
        matches, fps_, fns = match_clip(outcome.clip.events, outcome.predictions, tolerance_s)
        for label in {m.event.label for m in matches} | {p.label for p in fps_} | {e.label for e in fns}:
            t = totals.setdefault(label, {"tp": 0, "fp": 0, "fn": 0, "delays": []})
            t["tp"] += sum(1 for m in matches if m.event.label == label)
            t["fp"] += sum(1 for p in fps_ if p.label == label)
            t["fn"] += sum(1 for e in fns if e.label == label)
            t["delays"] += [m.delay_s for m in matches if m.event.label == label]

    all_delays = [d for t in totals.values() for d in t["delays"]]
    overall = _summary(
        sum(t["tp"] for t in totals.values()),
        sum(t["fp"] for t in totals.values()),
        sum(t["fn"] for t in totals.values()),
        all_delays,
        footage_s,
    )
    per_label = {
        label: _summary(t["tp"], t["fp"], t["fn"], t["delays"], footage_s)
        for label, t in sorted(totals.items())
    }
    return {
        "tolerance_s": tolerance_s,
        "clips": n_clips,
        "footage_s": footage_s,
        "overall": overall,
        "per_label": per_label,
    }
