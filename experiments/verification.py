"""Which pictures should the vision model see? Verification quality per view, on identical moments.

For every development clip one moment is chosen before any model runs:
  - fall clips: the moment the fall rule reports, or the labelled fall if the rule misses it;
  - everyday clips: the moment the rule wrongly reports, or else the most fall-like one, which is where
    the top of a person's box came down fastest.
Every configuration then judges the same moments, so differences come from the view alone.

"Far" repeats the test with the picture shrunk to 40% on a grey canvas of the original size. That imitates
a camera across a large room, where the person covers few pixels.

    python experiments/verification.py                 # all configurations, about 35 minutes on the GPU
    python experiments/verification.py --only full-8x640

Answers are cached in data/cache/verification/, so an interrupted run continues where it stopped.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np

from oculyx.bench.cli import filter_clips, rule_system
from oculyx.bench.runner import environment
from oculyx.bench.schema import load_suite
from oculyx.core.types import EventCandidate, EventKind, Frame
from oculyx.perceive.bench_system import blank_image
from oculyx.perceive.source import video_frames
from oculyx.perceive.tracking import IoUTracker
from oculyx.reason.prompts import PROMPT_VERSION
from oculyx.reason.views import ViewConfig

TOLERANCE_S = 2.0
FAR = 0.4
MOMENT_FIELDS = ("clip", "fall", "picked", "start", "detect")

# name -> (view, precision, far camera)
RUNS: dict[str, tuple[ViewConfig, str, bool]] = {
    "full-8x640": (ViewConfig("full", 8, 640), "nf4", False),
    "full-4x640": (ViewConfig("full", 4, 640), "nf4", False),
    "full-16x640": (ViewConfig("full", 16, 640), "nf4", False),
    "full-8x320": (ViewConfig("full", 8, 320), "nf4", False),
    "full-8x448": (ViewConfig("full", 8, 448), "nf4", False),
    "full-8x960": (ViewConfig("full", 8, 960), "nf4", False),
    "crop-8x448": (ViewConfig("crop", 8, fovea_side=448), "nf4", False),
    "foveated-8x224+320": (ViewConfig("foveated", 8, context_side=224, fovea_side=320), "nf4", False),
    "foveated-8x320+448": (ViewConfig("foveated", 8, context_side=320, fovea_side=448), "nf4", False),
    "far full-8x448": (ViewConfig("full", 8, 448), "nf4", True),
    "far full-8x640": (ViewConfig("full", 8, 640), "nf4", True),
    "far full-8x960": (ViewConfig("full", 8, 960), "nf4", True),
    "far crop-8x448": (ViewConfig("crop", 8, fovea_side=448), "nf4", True),
    "far foveated-8x320+448": (ViewConfig("foveated", 8, context_side=320, fovea_side=448), "nf4", True),
    # Follow-up: more pictures helped most above, and the crop helped far away. Do they combine?
    "full-16x448": (ViewConfig("full", 16, 448), "nf4", False),
    "crop-16x448": (ViewConfig("crop", 16, fovea_side=448), "nf4", False),
    "far full-16x448": (ViewConfig("full", 16, 448), "nf4", True),
    "far full-16x640": (ViewConfig("full", 16, 640), "nf4", True),
    "far crop-16x448": (ViewConfig("crop", 16, fovea_side=448), "nf4", True),
    "bf16 full-8x640": (ViewConfig("full", 8, 640), "bf16", False),
    "bf16 foveated-8x320+448": (ViewConfig("foveated", 8, context_side=320, fovea_side=448), "bf16", False),
}


def region_of(rows, lo: float, hi: float, shape) -> tuple[float, float, float, float] | None:
    """Everywhere the most confident person was between two times, as fractions of the picture."""
    boxes = [max(ds, key=lambda d: d.score).box for ts, ds in rows if lo <= ts <= hi and ds]
    if not boxes:
        return None
    b, (h, w) = np.array(boxes), shape[:2]
    x1, y1, x2, y2 = b[:, 0].min() / w, b[:, 1].min() / h, b[:, 2].max() / w, b[:, 3].max() / h
    return tuple(float(min(max(v, 0.0), 1.0)) for v in (x1, y1, x2, y2))


def most_fall_like(rows) -> tuple[float, float]:
    """Start and end of the steepest descent of a person's top edge within 1.2 s."""
    tops: dict[int, list] = {}
    tracker, best = IoUTracker(), (0.0, None)
    for ts, ds in rows:
        for t in tracker.update(ds, ts):
            d = t.detection
            seen = tops.setdefault(t.track_id, [])
            for t0, top, size in seen:
                if 0 < ts - t0 <= 1.2 and (drop := (d.box[1] - top) / size) > best[0]:
                    best = (drop, (t0, ts))
            seen.append((ts, d.box[1], max(d.width, d.height, 1.0)))
    middle = rows[len(rows) // 2][0]
    return best[1] or (middle, middle)


def moments(clips, system) -> list[dict]:
    out = []
    for clip in clips:
        rows, blank = system.detections(clip), blank_image(clip.path, system.settings)
        found = system.candidates(clip)
        fall = clip.events[0] if clip.events else None
        if fall:
            near = [c for c in found if fall.start_s - TOLERANCE_S <= c.ts_detect <= fall.end_s + TOLERANCE_S]
            start, detect = (
                (near[0].ts_start, near[0].ts_detect) if near else (fall.start_s, fall.end_s + 0.5)
            )
            picked = "rule" if near else "label"
        elif found:
            start, detect, picked = found[0].ts_start, found[0].ts_detect, "rule"
        else:
            start, low = most_fall_like(rows)
            detect, picked = low + 0.8, "steepest descent"  # the rule also waits 0.8 s for stillness
        lo, hi = EventCandidate(clip.camera_id, EventKind.FALL, start, detect, 1.0).clip_span
        out.append(
            {
                "clip": clip.clip_id,
                "path": str(clip.path),
                "subject": clip.conditions["subject"],
                "fall": fall is not None,
                "picked": picked,
                "lo": lo,
                "hi": hi,
                "start": start,
                "detect": detect,
                "region": region_of(rows, lo, hi, blank.shape),
            }
        )
    return out


def load_window(m: dict) -> list[tuple[int, float, bytes]]:
    """Full-resolution pictures of one moment, kept as high-quality JPEG so all of them fit in memory."""
    out = []
    for f in video_frames(Path(m["path"]), "x", target_fps=8.0):
        if m["lo"] <= f.ts <= m["hi"]:
            out.append(
                (f.index, f.ts, cv2.imencode(".jpg", f.image, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes())
            )
    return out


def unpack(window, far: bool) -> list[Frame]:
    frames = []
    for index, ts, jpeg in window:
        image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if far:
            h, w = image.shape[:2]
            small = cv2.resize(image, None, fx=FAR, fy=FAR, interpolation=cv2.INTER_AREA)
            canvas = np.full_like(image, 110)
            y, x = (h - small.shape[0]) // 2, (w - small.shape[1]) // 2
            canvas[y : y + small.shape[0], x : x + small.shape[1]] = small
            image = canvas
        frames.append(Frame("x", index, ts, image))
    return frames


def far_region(region):
    return region and tuple((1 - FAR) / 2 + FAR * v for v in region)


def auc(pos: list[float], neg: list[float]) -> float:
    """Chance that a random fall scores above a random everyday moment; ties count half."""
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))


def auc_interval(pos, neg, n=2000) -> tuple[float, float]:
    rng = np.random.default_rng(0)
    p, q = np.array(pos), np.array(neg)
    draws = [
        auc(list(p[rng.integers(0, len(p), len(p))]), list(q[rng.integers(0, len(q), len(q))]))
        for _ in range(n // 10)
    ]
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def summarise(name: str, rows: list[dict]) -> dict:
    view, precision, far = RUNS[name]
    pos = [r["p"] if r["p"] is not None else 0.5 for r in rows if r["fall"]]
    neg = [r["p"] if r["p"] is not None else 0.5 for r in rows if not r["fall"]]
    lat = sorted(r["latency_s"] for r in rows)
    return {
        "name": name,
        "view": asdict(view),
        "precision": precision,
        "far": far,
        "falls": len(pos),
        "everyday": len(neg),
        "falls_accepted": sum(p >= 0.5 for p in pos),
        "everyday_accepted": sum(p >= 0.5 for p in neg),
        "auc": auc(pos, neg),
        "auc_ci95": auc_interval(pos, neg),
        "unanswered": sum(r["p"] is None for r in rows),
        "visual_tokens_median": statistics.median(r["visual_tokens"] for r in rows),
        "latency_median_s": statistics.median(lat),
        "latency_p95_s": lat[round(0.95 * (len(lat) - 1))],
        "peak_vram_mb": rows[-1].get("peak_vram_mb"),
        "p": [None if r["p"] is None else round(r["p"], 4) for r in rows],  # in the order of `moments`
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--only", action="append", choices=list(RUNS))
    parser.add_argument("--out", type=Path, default=Path("bench/records/verification-dev.json"))
    parser.add_argument("--summary", action="store_true", help="only rebuild the record from cached answers")
    args = parser.parse_args()
    env, system = environment(), rule_system()
    clips = filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    chosen = moments(clips, system)
    cache = Path("data/cache/verification") / PROMPT_VERSION
    cache.mkdir(parents=True, exist_ok=True)

    def file(name: str) -> Path:
        return cache / (name.replace(" ", "_") + ".json")

    names = args.only or list(RUNS)
    todo = [n for n in names if not file(n).exists()]
    if todo and not args.summary:
        import torch

        from oculyx.reason.transformers_reasoner import TransformersReasoner

        windows = [load_window(m) for m in chosen]
        print(f"{len(windows)} moments, {sum(map(len, windows))} pictures", flush=True)
        for precision in ("nf4", "bf16"):
            runs = [n for n in todo if RUNS[n][1] == precision]
            if not runs:
                continue
            reasoner = TransformersReasoner(precision=precision)
            for name in runs:
                reasoner.view, _, far = RUNS[name]
                torch.cuda.reset_peak_memory_stats()
                rows = []
                for m, window in zip(chosen, windows, strict=True):
                    clip = unpack(window, far)
                    region = far_region(m["region"]) if far else m["region"]
                    cand = EventCandidate(
                        "x", EventKind.FALL, m["start"], m["detect"], 1.0, {"region": region}
                    )
                    a = reasoner.assess(cand, clip)
                    rows.append(
                        {
                            "clip": m["clip"],
                            "fall": m["fall"],
                            "p": a.probability,
                            "latency_s": round(a.latency_s, 4),
                            "visual_tokens": a.visual_tokens,
                            "peak_vram_mb": torch.cuda.max_memory_allocated() >> 20,
                        }
                    )
                file(name).write_text(json.dumps(rows), encoding="utf-8")
                s = summarise(name, rows)
                print(
                    f"{name:26} falls {s['falls_accepted']}/{s['falls']}  everyday {s['everyday_accepted']}/"
                    f"{s['everyday']}  AUC {s['auc']:.3f}  tokens {s['visual_tokens_median']:.0f}  "
                    f"{s['latency_median_s']:.2f} s  {s['peak_vram_mb']} MB",
                    flush=True,
                )
            reasoner.close()

    done = [n for n in RUNS if file(n).exists()]
    record = {
        "schema": "oculyx.verification/1",
        "suite": "gmdcsa24[!subject=4]",
        "prompt": PROMPT_VERSION,
        "env": env,
        "libraries": {n: version(n) for n in ("torch", "transformers", "bitsandbytes")},
        "far_scale": FAR,
        "moments": [
            {k: round(m[k], 3) if k in ("start", "detect") else m[k] for k in MOMENT_FIELDS} for m in chosen
        ],
        "runs": [summarise(n, json.loads(file(n).read_text(encoding="utf-8"))) for n in done],
    }
    text = json.dumps(record, indent=1)
    text = re.sub(r"\n {3,}", " ", text)  # one line per moment and per run
    args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"record: {args.out} ({len(done)} of {len(RUNS)} configurations)")


if __name__ == "__main__":
    main()
