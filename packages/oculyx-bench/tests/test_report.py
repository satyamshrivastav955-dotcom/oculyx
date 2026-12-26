from pathlib import Path

import pytest

from oculyx.bench import report
from oculyx.bench.metrics import ClipOutcome, compute_metrics
from oculyx.bench.schema import ClipRecord, LabelledEvent, Prediction

REPO = Path(__file__).resolve().parents[3]

B0 = {
    "schema": "oculyx.b0/1",
    "model": "M",
    "device": "GPU",
    "total_vram_mb": 6000,
    "transformers": "5",
    "torch": "2",
    "weights_mb": {"bf16": 4000},
    "runs": [
        {"precision": "bf16", "frames": 4, "resolution": "448x252", "visual_tokens": 224,
         "prefill_s": 0.18, "peak_vram_mb": 4133},
        {"precision": "bf16", "frames": 64, "resolution": "448x252", "error": "CUDA out of memory"},
    ],
}  # fmt: skip


def doc(body="stale\n"):
    return f"intro\n<!-- generated:b0 -->\n{body}<!-- /generated:b0 -->\noutro\n"


def test_block_is_regenerated_from_record():
    out, changed = report.update(doc(), {"b0": B0})
    assert changed == ["b0"]
    assert "| bf16 | 4 x 448x252 | 224 | 0.18 | 4133 |" in out
    assert "| bf16 | 64 x 448x252 | | OOM | |" in out
    assert out.startswith("intro\n") and out.endswith("outro\n")


def test_up_to_date_block_reports_no_change():
    once, _ = report.update(doc(), {"b0": B0})
    twice, changed = report.update(once, {"b0": B0})
    assert twice == once and changed == []


def test_missing_record_is_an_error():
    with pytest.raises(report.ReportError, match="do not exist"):
        report.update(doc(), {})


def test_every_measurement_is_published():
    text = (REPO / "BENCHMARKS.md").read_text(encoding="utf-8")
    assert report.shown(text) == set(report.load_records(REPO / "bench" / "records"))


def test_runs_are_compared_in_one_table():
    clips = [
        ClipRecord(n, Path(n), 30, 60, "c", e) for n, e in [("a", (LabelledEvent("fall", 5, 6),)), ("b", ())]
    ]
    outcomes = [
        ClipOutcome(clips[0], (Prediction("fall", 6.5), Prediction("fall", 20.8))),
        ClipOutcome(clips[1], (Prediction("fall", 3.0),)),
    ]
    run = {
        "metrics": compute_metrics(outcomes),
        "env": {"git": "abc123"},
        "per_clip": [
            {
                "clip": o.clip.clip_id,
                "events": [[e.label, e.start_s, e.end_s] for e in o.clip.events],
                "predictions": [[p.label, p.alert_time_s] for p in o.predictions],
            }
            for o in outcomes
        ],
        "system_stats": {
            "assessments": [
                {"clip": "a", "ts": 5.7, "latency_s": 0.8, "verdict": "unconfirmed"},  # unsure, but right
                {"clip": "a", "ts": 20.0, "latency_s": 0.8, "verdict": "unconfirmed"},
                {"clip": "b", "ts": 2.2, "latency_s": 0.8, "verdict": "confirmed"},
            ]
        },
    }
    text = "<!-- compare:falls\n**Now** | run-2\nAlso now | run-2\n-->\n<!-- /compare:falls -->\n"
    out, changed = report.update(text, {"run-2": run})
    assert changed == ["falls"] and report.shown(out) == {"run-2"}
    assert (
        out.count('| 1 of 1 | 2, 1 of them only "possible" | 1.00 [0.21-1.00] | 0.33 [0.06-0.79] | 1.50 |')
        == 2
    )
    assert "| **Now** |" in out and "`abc123`" in out and report.update(out, {"run-2": run})[1] == []


def test_unknown_schema_is_an_error():
    with pytest.raises(report.ReportError, match="no renderer"):
        report.update(doc(), {"b0": {"schema": "other"}})


def test_the_delay_table_names_the_falls_that_it_leaves_out():
    record = {
        "schema": "oculyx.alarm-delay/1",
        "suite": "s",
        "env": {"git": "abc123", "timestamp_utc": "now", "hardware": {}},
        "rows": [{}, {}],
        "without_alarm": ["quiet.mp4"],
        "summary": {
            "noticed_s": {"median": 2.0, "slowest": 3.0},
            "raised_s": {"median": 3.25, "slowest": 4.5},
            "received_s": {"median": 3.3, "slowest": 4.6},
            "from_noticed_to_received_s": 1.3,
        },
    }
    out = report.render(record)
    assert "| The rule noticed the fall | 2.0 | 3.0 |" in out
    assert "2 falls" in out and "not counted: `quiet.mp4`" in out


def test_the_posture_comparison_counts_what_each_way_finds():
    def way(first, second, wrong):
        return [
            {"suite": "hare", "clip": "a", "fall": True, "alarms": [1.0] * first, "found": first},
            {"suite": "gmdcsa24", "clip": "b", "fall": True, "alarms": [], "found": second},
            {"suite": "hare", "clip": "c", "fall": False, "alarms": [2.0] * wrong, "found": None},
        ]

    env = {"hardware": {}, "git": "abc", "timestamp_utc": "now"}
    doc = {
        "schema": "oculyx.posture/1",
        "env": env,
        "systems": {"outline": "old", "posture": "new"},
        "clips": {"outline": way(True, False, 0), "posture": way(True, True, 1)},
    }
    text = report.render(doc)
    assert "| HARE | 1 | 1 | 1 | 1 | 0 | 1 |" in text and "| **All** | 2 | 1 | 2 | 1 | 0 | 1 |" in text
    assert "only the second finds: 1. Falls that only the first finds: 0." in text


def test_slow_pictures_are_summed_over_the_datasets():
    rows = [
        {"way": way, "suite": suite, "rate": "5 a second", "found": found, "false": 1}
        for way, found in (("outline", 2), ("posture", 3))
        for suite in ("hare", "caucafall")
    ]
    env = {"hardware": {}, "git": "abc", "timestamp_utc": "now"}
    doc = {"schema": "oculyx.posture-slow/1", "env": env, "falls": 9, "others": 9, "rows": rows}
    assert "| 5 a second | 4 | 6 | 2 | 2 |" in report.render(doc)
