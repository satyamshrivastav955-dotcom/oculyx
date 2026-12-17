from pathlib import Path

import pytest

from oculyx.bench.metrics import ClipOutcome, compute_metrics, match_clip
from oculyx.bench.schema import ClipRecord, LabelledEvent, Prediction


def clip(events, duration=100.0, clip_id="c"):
    return ClipRecord(clip_id, Path(f"{clip_id}.mp4"), 10.0, duration, "cam", tuple(events))


FALL = LabelledEvent("fall", 10.0, 14.0)


def test_alert_inside_window_is_true_positive():
    m, fp, fn = match_clip([FALL], [Prediction("fall", 11.0)], tolerance_s=2.0)
    assert (len(m), len(fp), len(fn)) == (1, 0, 0)
    assert m[0].delay_s == pytest.approx(1.0)


def test_tolerance_is_applied_on_both_sides():
    for t, expected in [(7.9, 0), (8.0, 1), (16.0, 1), (16.1, 0)]:
        m, _, _ = match_clip([FALL], [Prediction("fall", t)], tolerance_s=2.0)
        assert len(m) == expected, t


def test_wrong_label_is_fp_and_fn():
    m, fp, fn = match_clip([FALL], [Prediction("fire", 11.0)], tolerance_s=2.0)
    assert (len(m), len(fp), len(fn)) == (0, 1, 1)


def test_duplicate_alert_for_one_event_counts_as_false_positive():
    preds = [Prediction("fall", 11.0), Prediction("fall", 12.0)]
    m, fp, fn = match_clip([FALL], preds, tolerance_s=2.0)
    assert (len(m), len(fp), len(fn)) == (1, 1, 0)


def test_two_events_two_alerts():
    events = [LabelledEvent("fall", 10, 12), LabelledEvent("fall", 50, 52)]
    preds = [Prediction("fall", 50.5), Prediction("fall", 10.5)]
    m, fp, fn = match_clip(events, preds, tolerance_s=1.0)
    assert (len(m), len(fp), len(fn)) == (2, 0, 0)


def test_perfect_system():
    out = ClipOutcome(clip([FALL]), (Prediction("fall", 11.0),))
    r = compute_metrics([out])
    assert r["overall"]["precision"] == 1.0
    assert r["overall"]["recall"] == 1.0
    assert r["overall"]["f1"] == 1.0
    assert r["overall"]["fp_per_camera_day"] == 0.0


def test_silent_system_has_zero_recall_and_undefined_precision():
    r = compute_metrics([ClipOutcome(clip([FALL]), ())])
    assert r["overall"]["recall"] == 0.0
    assert r["overall"]["precision"] is None  # no alerts: precision is undefined, not 1.0
    assert r["overall"]["f1"] is None


def test_false_alerts_per_camera_day():
    # 2 false alerts in 1 hour of footage -> 48 per camera-day
    out = ClipOutcome(clip([], duration=3600.0), (Prediction("fire", 5), Prediction("fall", 9)))
    r = compute_metrics([out])
    assert r["overall"]["fp"] == 2
    assert r["overall"]["fp_per_camera_day"] == pytest.approx(48.0)
    assert r["overall"]["precision"] == 0.0
    assert r["overall"]["recall"] is None  # no ground-truth events in this footage
    assert r["overall"]["f1"] is None


def test_per_label_breakdown_and_delay_stats():
    clips = [
        ClipOutcome(clip([FALL], clip_id="a"), (Prediction("fall", 11.0),)),
        ClipOutcome(clip([FALL], clip_id="b"), (Prediction("fall", 13.0),)),
        ClipOutcome(clip([LabelledEvent("fire", 1, 9)], clip_id="c"), ()),
    ]
    r = compute_metrics(clips)
    assert r["per_label"]["fall"]["recall"] == 1.0
    assert r["per_label"]["fire"]["recall"] == 0.0
    assert r["per_label"]["fall"]["alert_delay_median_s"] == pytest.approx(2.0)
    assert r["overall"]["tp"] == 2 and r["overall"]["fn"] == 1


def test_wilson_interval_known_values():
    from oculyx.bench.metrics import wilson_interval

    lo, hi = wilson_interval(28, 30)
    assert lo == pytest.approx(0.787, abs=0.002) and hi == pytest.approx(0.982, abs=0.002)
    assert wilson_interval(0, 0) is None
    lo, hi = wilson_interval(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.278, abs=0.002)


def test_summary_reports_intervals():
    r = compute_metrics([ClipOutcome(clip([FALL]), (Prediction("fall", 11.0),))])
    lo, hi = r["overall"]["recall_ci95"]
    assert lo < 1.0 == hi
