"""How often does the timeline wrongly say someone got up?

Usage: python -m oculyx.bench.outcomes --suite-dir data/suites/gmdcsa24 --where-not subject=4

GMDCSA24 has no clip in which a person gets up after a fall, so every recovery reported there is
false. That makes it a test of false recoveries only: it says nothing about catching real ones.
Runs from cached detections if the `rule` benchmark has been run before.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from oculyx.bench.cli import filter_clips, rule_system
from oculyx.bench.schema import load_suite


def main() -> None:
    from oculyx.events.monitor import SceneMonitor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite-dir", type=Path, required=True)
    parser.add_argument("--where", action="append", default=[])
    parser.add_argument("--where-not", action="append", default=[])
    args = parser.parse_args()
    system = rule_system()
    counts: Counter[str] = Counter()
    for clip in filter_clips(load_suite(args.suite_dir), args.where, args.where_not):
        if not clip.events:
            continue
        scene, opened = SceneMonitor(), []
        for frame, tracks, found in system.replay(clip):
            opened += scene.update(frame.ts, tracks, found).opened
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
