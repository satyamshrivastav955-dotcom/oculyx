"""Run a system over a suite and produce a self-describing results document."""

from __future__ import annotations

import datetime as dt
import platform
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

from oculyx import core
from oculyx.bench import __version__
from oculyx.bench.metrics import ClipOutcome, compute_metrics
from oculyx.bench.schema import ClipRecord
from oculyx.bench.systems import System
from oculyx.core.hardware import classify_tier, detect_hardware

RESULTS_SCHEMA = "oculyx.results/1"


def _git_describe() -> str | None:
    try:
        out = subprocess.run(  # noqa: S603
            ["git", "describe", "--always", "--dirty"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return out.stdout.strip() or None


def environment() -> dict:
    hw = detect_hardware(check_runtimes=False)
    return {
        "oculyx_core": core.__version__,
        "oculyx_bench": __version__,
        "git": _git_describe(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "tier": classify_tier(hw).tier.value,
        "hardware": hw.to_dict(),
        "timestamp_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def run_suite(suite_name: str, clips: list[ClipRecord], system: System, tolerance_s: float = 2.0) -> dict:
    outcomes, per_clip = [], []
    total_wall = 0.0
    for clip in clips:
        start = time.perf_counter()
        predictions = tuple(system.process_clip(clip))
        wall = time.perf_counter() - start
        total_wall += wall
        outcomes.append(ClipOutcome(clip, predictions))
        per_clip.append(
            {
                "clip": clip.clip_id,
                "duration_s": clip.duration_s,
                "wall_s": round(wall, 4),
                "realtime_factor": round(clip.duration_s / wall, 2) if wall > 0 else None,
                "events": [[e.label, e.start_s, e.end_s] for e in clip.events],
                "predictions": [[p.label, round(p.alert_time_s, 3)] for p in predictions],
            }
        )
    footage = sum(c.duration_s for c in clips)
    return {
        "schema": RESULTS_SCHEMA,
        "suite": suite_name,
        "system": system.name,
        "env": environment(),
        "metrics": compute_metrics(outcomes, tolerance_s),
        "throughput": {
            "total_wall_s": round(total_wall, 3),
            "footage_s": footage,
            "realtime_factor": round(footage / total_wall, 2) if total_wall > 0 else None,
        },
        "per_clip": per_clip,
        **({"system_stats": system.stats()} if hasattr(system, "stats") else {}),
    }


def format_markdown(results: dict) -> str:
    m = results["metrics"]
    lines = [
        f"### {results['suite']} / {results['system']}",
        "",
        f"{m['clips']} clips, {m['footage_s']:.0f} s of footage, tolerance +/-{m['tolerance_s']} s. "
        f"Hardware tier `{results['env']['tier']}`, commit `{results['env']['git']}`, "
        f"{results['env']['timestamp_utc']}.",
        "",
        "| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |",  # noqa: E501
        "|---|---|---|---|---|---|---|---|---|",
    ]

    def ci(interval):
        return "" if not interval else f" [{interval[0]:.2f}-{interval[1]:.2f}]"

    def fmt(v, digits=2):
        return "n/a" if v is None else f"{v:.{digits}f}"

    for name, s in [("**all**", m["overall"]), *sorted(m["per_label"].items())]:
        lines.append(
            f"| {name} | {s['tp']} | {s['fp']} | {s['fn']} | "
            f"{fmt(s['precision'])}{ci(s.get('precision_ci95'))} | "
            f"{fmt(s['recall'])}{ci(s.get('recall_ci95'))} | {fmt(s['f1'])} | "
            f"{fmt(s['fp_per_camera_day'], 1)} | "
            f"{fmt(s['alert_delay_median_s'])} |"
        )
    return "\n".join(lines) + "\n"


def write_results(results: dict, out_dir: Path) -> Path:
    import json

    out_dir.mkdir(parents=True, exist_ok=True)
    import re

    name = f"{results['suite']}__{results['system']}".replace("[!", "-not-").replace("[", "-only-")
    safe = re.sub(r"[^A-Za-z0-9_.+@=-]+", "_", name).strip("_")
    path = out_dir / f"{safe}.json"
    path.write_text(json.dumps(results, indent=2, default=str) + "\n", encoding="utf-8")
    return path
