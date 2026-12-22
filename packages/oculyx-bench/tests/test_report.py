from pathlib import Path

import pytest

from oculyx.bench import report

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
    shown = {m["name"] for m in report.BLOCK.finditer(text)}
    assert shown == set(report.load_records(REPO / "bench" / "records"))


def test_unknown_schema_is_an_error():
    with pytest.raises(report.ReportError, match="no renderer"):
        report.update(doc(), {"b0": {"schema": "other"}})
