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


def compute_metrics(outcomes: Iterable[ClipOutcome], tolerance_s: float = 2.0) -> dict:
    """`alert_delay_*` is alert time minus the start of the fall, on the clip's own clock."""
    clips = list(outcomes)
    footage_s = sum(o.clip.duration_s for o in clips)
    delays: list[float] = []
    fp = fn = 0
    for o in clips:
        matches, false_positives, missed = match_clip(o.clip.events, o.predictions, tolerance_s)
        delays += [m.delay_s for m in matches]
        fp, fn = fp + len(false_positives), fn + len(missed)
    tp = len(delays)
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    return {
        "tolerance_s": tolerance_s,
        "clips": len(clips),
        "footage_s": footage_s,
        "overall": {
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
        },
    }
