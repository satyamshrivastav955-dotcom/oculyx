"""How much does the pipeline lose when the video gets worse?

Every row repeats the fall benchmark on the development clips with one thing changed.

  timing    fewer pictures per second, lost pictures and short outages. Uses saved detections, so it takes
            seconds and needs no GPU. Also plays each fall backwards after it, to test whether someone
            getting up is noticed: no public clip here shows that.
  pictures  darker, noisier, blurred and smaller pictures. Runs the person detector again and then the
            vision model, about 6 minutes per change on the GPU.

    python experiments/robustness.py timing
    python experiments/robustness.py pictures [--only NAME]

Results are cached in data/cache/, so an interrupted run continues where it stopped.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import statistics
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from oculyx.bench.cli import filter_clips, make_system, rule_system
from oculyx.bench.metrics import ClipOutcome, compute_metrics
from oculyx.bench.rule_system import ahead, one_per_fall
from oculyx.bench.runner import environment
from oculyx.bench.schema import ClipRecord, Prediction, load_suite
from oculyx.core.types import Detection, EventCandidate, Frame
from oculyx.events.monitor import Outcome, SceneMonitor
from oculyx.perceive.source import video_frames
from oculyx.perceive.view import light, view_problem

RECORDS = Path("bench/records")
Rows = list[tuple[float, list[Detection]]]


# ---- timing: changes to the saved detections


def every(n: int) -> Callable[[Rows, object], Rows]:
    return lambda rows, _: rows[::n]


def lose(share: float, seed: int) -> Callable[[Rows, object], Rows]:
    def change(rows: Rows, clip) -> Rows:
        rng = random.Random(f"{seed}-{clip.clip_id}")  # noqa: S311 - an experiment, not a secret
        return [r for r in rows if rng.random() >= share]

    return change


def outage(seconds: float) -> Callable[[Rows, object], Rows]:
    """No pictures around the middle of the fall itself: the worst possible moment."""

    def change(rows: Rows, clip) -> Rows:
        if not clip.events:
            return rows
        middle = (clip.events[0].start_s + clip.events[0].end_s) / 2
        return [r for r in rows if abs(r[0] - middle) > seconds / 2]

    return change


TIMING: dict[str, list[Callable]] = {
    "10 pictures per second (as shipped)": [every(1)],
    "5 pictures per second": [every(2)],
    "3.3 pictures per second": [every(3)],
    "2 pictures per second": [every(5)],
    "10% of pictures lost": [lose(0.1, s) for s in range(3)],
    "30% of pictures lost": [lose(0.3, s) for s in range(3)],
    "50% of pictures lost": [lose(0.5, s) for s in range(3)],
    "0.5 s outage in the middle of every fall": [outage(0.5)],
    "1 s outage in the middle of every fall": [outage(1.0)],
}


def score(clips, system, change) -> dict:
    outcomes = []
    for clip in clips:
        found = [c for _, _, cs in system.replay(clip, change(system.seen(clip).rows, clip)) for c in cs]
        outcomes.append(
            ClipOutcome(clip, tuple(Prediction("fall", c.ts_detect) for c in one_per_fall(found)))
        )
    return compute_metrics(outcomes)["overall"]


def timing(clips, system) -> dict:
    rows = []
    for name, changes in TIMING.items():
        m = [score(clips, system, c) for c in changes]
        row = {
            "name": name,
            "found": statistics.mean(x["tp"] for x in m),
            "false": statistics.mean(x["fp"] for x in m),
            "delay_s": statistics.mean(x["alert_delay_median_s"] for x in m),
            "repeats": len(m),
        }
        rows.append(row)
        print(
            f"{name:42} found {row['found']:.1f}  false {row['false']:.1f}  delay {row['delay_s']:.2f} s",
            flush=True,
        )
    falls = sum(bool(c.events) for c in clips)
    return {"rows": rows, "falls": falls, "getting_up": getting_up(clips, system)}


def getting_up(clips, system) -> dict:
    """Each fall, two seconds on the floor, then the same clip backwards."""
    counts, delays = dict.fromkeys(["falls", "recovered", "still down", "lost"], 0), []
    for clip in clips:
        if not clip.events:
            continue
        rows = system.seen(clip).rows
        end, turn = rows[-1][0], 2 * rows[-1][0] + 2.0
        wait = [(end + 0.1 * (i + 1), rows[-1][1]) for i in range(19)]
        scene, opened = SceneMonitor(), []
        for frame, tracks, found in system.replay(clip, rows + wait + [(turn - t, d) for t, d in rows[::-1]]):
            update = scene.update(frame.ts, tracks, found)
            opened += [i for i in update.opened if frame.ts <= end + 2.0]
        if not opened:
            continue
        counts["falls"] += 1
        first = opened[0]
        name = {Outcome.RECOVERED: "recovered", Outcome.DOWN: "still down", Outcome.LOST: "lost"}
        counts[name[first.outcome]] += 1
        if first.outcome is Outcome.RECOVERED and first.outcome_ts is not None:
            # Backwards, the person is up again at the mirrored start of the fall.
            delays.append(first.outcome_ts + 1.0 - (turn - clip.events[0].start_s))
    result = {**counts, "delay_median_s": statistics.median(delays) if delays else None}
    print("getting up:", result)
    return result


# ---- pictures: changes to what the detector and the vision model see


def dim(share: float) -> Callable[[np.ndarray], np.ndarray]:
    """Less light: every value scaled down, with the sensor noise that then dominates."""

    def change(image: np.ndarray) -> np.ndarray:
        noise = np.random.default_rng(image[::16, ::16].sum()).normal(0, 3, image.shape)
        return np.clip(image * share + noise, 0, 255).astype(np.uint8)

    return change


def noisy(image: np.ndarray) -> np.ndarray:
    noise = np.random.default_rng(image[::16, ::16].sum()).normal(0, 25, image.shape)
    return np.clip(image + noise, 0, 255).astype(np.uint8)


def smaller(side: int) -> Callable[[np.ndarray], np.ndarray]:
    def change(image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        k = side / max(h, w)
        small = cv2.resize(image, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)

    return change


PICTURES: dict[str, Callable[[np.ndarray], np.ndarray]] = {
    "as filmed": lambda image: image,
    "half the light": dim(0.5),
    "a quarter of the light": dim(0.25),
    "an eighth of the light": dim(0.125),
    "a sixteenth of the light": dim(0.0625),
    "strong noise": noisy,
    "out of focus": lambda image: cv2.GaussianBlur(image, (0, 0), 4),
    "320 pixels wide": smaller(320),
    "160 pixels wide": smaller(160),
}


Moment = tuple[ClipRecord, EventCandidate]


def pictures(clips, system, only: list[str]) -> dict:
    shipped = make_system("shipped")
    store = Path("data/cache/robustness") / shipped.cache_root.name
    store.mkdir(parents=True, exist_ok=True)
    loaded: dict[str, object] = {}

    def scores(name: str, change, moments: list[Moment]) -> list[float | None]:
        """What the vision model says about each moment when it sees the changed pictures."""

        def file(clip: ClipRecord, cand: EventCandidate) -> Path:
            slug = re.sub(r"\W+", "-", name)
            return store / f"{slug}-{clip.clip_id}-{cand.ts_start:.3f}-{cand.ts_detect:.3f}.json"

        def read(moment: Moment) -> tuple[Moment, list[Frame]]:
            return moment, [replace(f, image=change(f.image)) for f in shipped._clip_frames(*moment)]

        for (clip, cand), frames in ahead(read, [m for m in moments if not file(*m).exists()]):
            if "reasoner" not in loaded:
                loaded["reasoner"] = shipped._make()
            answer = loaded["reasoner"].assess(cand, frames).probability
            file(clip, cand).write_text(json.dumps(answer), encoding="utf-8")
        return [json.loads(file(*m).read_text(encoding="utf-8")) for m in moments]

    firsts = [next(video_frames(c.path, "x", max_side=system.settings.max_side)).image for c in clips]
    rows = []
    for name, change in PICTURES.items():
        if only and name not in only:
            continue
        key = f"{system.detector_key}+{re.sub(r'[^a-z0-9]+', '-', name)}"
        how = key, system.settings, system._make_detector
        system.cache.compute([c.path for c in clips], *how, change)
        found = [system.cache.get_or_compute(c.path, *how).rows for c in clips]
        seen = [any(d.score >= 0.5 for d in people) for clip in found for _, people in clip]
        moments = [
            (clip, cand)
            for clip, clip_rows in zip(clips, found, strict=True)
            for _, _, cands in system.replay(clip, clip_rows)
            for cand in cands
        ]
        verdicts = [shipped.vision.judge(p) for p in scores(name, change, moments)]

        def alerts(kept, moments=moments) -> list[ClipOutcome]:
            left: dict[str, list[EventCandidate]] = {c.clip_id: [] for c in clips}
            for (clip, cand), keep in zip(moments, kept, strict=True):
                left[clip.clip_id] += [cand] * keep
            times = {i: [Prediction("fall", c.ts_detect) for c in one_per_fall(cs)] for i, cs in left.items()}
            return [ClipOutcome(c, tuple(times[c.clip_id])) for c in clips]

        a = compute_metrics(alerts([True] * len(moments)))["overall"]
        b = compute_metrics(alerts([v != "rejected" for v in verdicts]))["overall"]
        changed = [change(image) for image in firsts]
        levels = [light(image) for image in changed]
        rows.append(
            {
                "name": name,
                "person_seen": sum(seen) / len(seen),
                "rule": {"found": a["tp"], "false": a["fp"]},
                "shipped": {"found": b["tp"], "false": b["fp"], "unsure": verdicts.count("unconfirmed")},
                "brightness_median": statistics.median(x for x, _ in levels),
                "brightness_range": [min(x for x, _ in levels), max(x for x, _ in levels)],
                "spread_min": min(y for _, y in levels),
                "warned": sum(view_problem(image) is not None for image in changed) / len(changed),
            }
        )
        r = rows[-1]
        print(
            f"{name:26} person seen {r['person_seen']:.0%}  rule {a['tp']}/{a['fp']}  "
            f"shipped {b['tp']}/{b['fp']}  brightness {r['brightness_median']:.0f}  "
            f"least spread {r['spread_min']:.0f}  warned {r['warned']:.0%}",
            flush=True,
        )
    return {"rows": rows, "falls": sum(bool(c.events) for c in clips), "system": shipped.name}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("part", choices=["timing", "pictures"])
    parser.add_argument("--only", action="append", default=[], choices=list(PICTURES))
    args = parser.parse_args()
    env, clips = environment(), filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    system = rule_system()
    part = timing(clips, system) if args.part == "timing" else pictures(clips, system, args.only)
    record = {
        "schema": f"oculyx.robustness-{args.part}/1",
        "suite": "gmdcsa24[!subject=4]",
        "env": env,
        **part,
    }
    if not args.only:
        path = RECORDS / f"robustness-{args.part}-dev.json"
        path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"record: {path}")


if __name__ == "__main__":
    main()
