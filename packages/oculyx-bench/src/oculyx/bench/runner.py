"""Run a system over a suite and produce a self-describing results document."""

from __future__ import annotations

import datetime as dt
import json
import platform
import re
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
from oculyx.core.hardware import detect_hardware
from oculyx.core.power import full_speed

RESULTS_SCHEMA = "oculyx.results/1"


def _git_describe() -> str | None:
    """The commit that is measured, with "-dirty" if the code differs from it. A changed text does not
    count, because it cannot change a number."""

    def git(*args: str) -> str:
        command = ["git", *args]
        run = subprocess.run(command, capture_output=True, text=True, timeout=10, check=True)  # noqa: S603
        return run.stdout.strip()

    try:
        changed = git("status", "--porcelain", "--", ":/packages", ":/experiments", ":/uv.lock")
        return git("describe", "--always") + ("-dirty" if changed else "")
    except (subprocess.SubprocessError, OSError):
        return None


def environment() -> dict:
    """To be called when a measurement starts, because the code may have changed when it ends. From here on
    the program runs at full speed, as the product does."""
    return {
        "oculyx_core": core.__version__,
        "oculyx_bench": __version__,
        "git": _git_describe(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "hardware": detect_hardware().to_dict(),
        "full_speed": full_speed(),
        "timestamp_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def run_suite(suite_name: str, clips: list[ClipRecord], system: System, tolerance_s: float = 2.0) -> dict:
    env, outcomes, per_clip = environment(), [], []
    total_wall = 0.0
    if hasattr(system, "prepare"):
        system.prepare(clips)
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
        "env": env,
        "metrics": compute_metrics(outcomes, tolerance_s),
        "throughput": {
            "total_wall_s": round(total_wall, 3),
            "footage_s": footage,
            "realtime_factor": round(footage / total_wall, 2) if total_wall > 0 else None,
        },
        "per_clip": per_clip,
        **({"system_stats": system.stats()} if hasattr(system, "stats") else {}),
    }


def write_results(results: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"{results['suite']}__{results['system']}".replace("[!", "-not-").replace("[", "-only-")
    safe = re.sub(r"[^A-Za-z0-9_.+@=-]+", "_", name).strip("_")
    path = out_dir / f"{safe}.json"
    path.write_text(json.dumps(results, indent=2, default=str) + "\n", encoding="utf-8")
    return path
