"""How often does the timeline wrongly say someone got up?

Usage: python -m oculyx.bench.outcomes --suite-dir data/suites/gmdcsa24 --where-not subject=4

GMDCSA24 has no clip in which a person gets up after a fall, so every recovery reported there is
false. That makes it a test of false recoveries only: it says nothing about catching real ones.
Runs from the detection cache of the matching `fall:` benchmark.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from oculyx.bench.cli import filter_clips, make_system
from oculyx.bench.schema import load_suite


def main() -> None:
    from oculyx.core.types import Frame
    from oculyx.events.monitor import SceneMonitor
    from oculyx.perceive.bench_system import blank_image
    from oculyx.perceive.rules.fall import FallRule
    from oculyx.perceive.tracking import IoUTracker

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite-dir", type=Path, required=True)
    parser.add_argument("--system", default="fall:nano")
    parser.add_argument("--where", action="append", default=[])
    parser.add_argument("--where-not", action="append", default=[])
    args = parser.parse_args()
    system = make_system(args.system)
    counts: Counter[str] = Counter()
    for clip in filter_clips(load_suite(args.suite_dir), args.where, args.where_not):
        if not clip.events:
            continue
        rows = system.cache.get_or_compute(
            clip.path, system.detector_key, system.settings, system._make_detector
        )
        tracker, rule, scene, opened = IoUTracker(), FallRule(system.rule_config), SceneMonitor(), []
        blank = blank_image(clip.path, system.settings)
        for i, (ts, detections) in enumerate(rows):
            tracks = tracker.update(detections, ts)
            found = rule.update(Frame(clip.camera_id, i, ts, blank), tracks)
            opened += scene.update(ts, tracks, found).opened
        counts["fall clips"] += 1
        counts["incidents"] += len(opened)
        for incident in opened:
            counts[f"outcome {incident.outcome}"] += 1
            if incident.outcome == "recovered":
                print(f"false recovery: {clip.clip_id} at {incident.outcome_ts:.1f} s")
    for name, n in counts.items():
        print(f"{name}: {n}")


if __name__ == "__main__":
    main()
