"""Scores the product on clips of which only the action is known, not when it happens: HARE.

Usage: python -m oculyx.bench.whole_clips --suite hare --suite-dir data/suites/hare --out FILE

  * A clip of a fall is found if an alarm is raised while it plays or within two seconds after its end; the
    vision model may need that long. Which moment of the clip set off the alarm is not checked.
  * Any other clip with an alarm is a false alarm.
  * A clip may end before the person has lain still for as long as the rule wants. So the rule alone is also
    run with the last picture of every clip, falls and others, held for two seconds. A camera would not show
    that of somebody who is getting up again, so it is an upper limit and not the result.
  * Several cameras filmed the same falls and one person falls many times, so clips are not independent. The
    interval therefore comes from drawing people again and again, not clips. Clips without a name are grouped
    by recording.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from oculyx.bench.cli import make_system
from oculyx.bench.full_system import FullSystem
from oculyx.bench.rule_system import Rows, RuleSystem
from oculyx.bench.runner import environment
from oculyx.bench.schema import ClipRecord, load_suite

SCHEMA = "oculyx.whole-clips/1"
AFTER_S = 2.0
FALL = "Fall"


def held(rows: Rows, seconds: float = AFTER_S) -> Rows:
    """The clip as if its last picture had stayed for some time."""
    if len(rows) < 2:
        return rows
    (last, seen), step = rows[-1], (rows[-1][0] - rows[0][0]) / (len(rows) - 1)
    return rows + [(last + step * (i + 1), seen) for i in range(round(seconds / step))]


def group(clip: dict[str, Any]) -> str:
    return clip["person"] or f"recording {clip['recording']}"


def interval(falls: list[dict[str, Any]], draws: int = 10_000) -> tuple[float, float]:
    """95% interval of the share of falls found, from drawing whole people with replacement."""
    people: dict[str, list[bool]] = defaultdict(list)
    for clip in falls:
        people[group(clip)].append(bool(clip["alarms"]))
    found = np.array([sum(v) for v in people.values()])
    total = np.array([len(v) for v in people.values()])
    drawn = np.random.default_rng(0).integers(0, len(people), (draws, len(people)))
    low, high = np.percentile(found[drawn].sum(axis=1) / total[drawn].sum(axis=1), [2.5, 97.5])
    return round(float(low), 3), round(float(high), 3)


def score(clip: ClipRecord, system: FullSystem) -> dict[str, Any]:
    rule: RuleSystem = system.rule
    known = len(system.stats()["assessments"])
    alarms = system.process_clip(clip)
    checks = system.stats()["assessments"][known:]
    kept = [c["verdict"] for c in checks if c["verdict"] != "rejected"]
    late = rule.replay(clip, held(rule.seen(clip).rows))
    return {
        "clip": clip.clip_id,
        "shows": clip.conditions["shows"],
        "person": clip.conditions["person"],
        "recording": clip.conditions["recording"],
        "duration_s": clip.duration_s,
        "alarms": [
            [round(a.alert_time_s, 3), verdict]
            for a, verdict in zip(alarms, kept, strict=True)
            if a.alert_time_s <= clip.duration_s + AFTER_S
        ],
        "rule": len(checks),  # everything the rule reports is checked
        "rule_held": sum(len(found) for _, _, found in late),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--suite-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    env = environment()
    system = make_system("shipped")
    assert isinstance(system, FullSystem)
    clips = load_suite(args.suite_dir)
    system.prepare(clips)
    rows = [score(c, system) for c in clips]
    doc = {
        "schema": SCHEMA,
        "suite": args.suite,
        "system": system.name,
        "env": env,
        "after_s": AFTER_S,
        "found_ci95": interval([r for r in rows if r["shows"] == FALL]),
        "clips": rows,
    }
    args.out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(args.out)


if __name__ == "__main__":
    main()
