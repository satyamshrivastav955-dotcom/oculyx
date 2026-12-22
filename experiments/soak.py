"""Does anything grow, slow down or get lost when Oculyx runs for a long time?

All development clips are played one after the other, again and again, as one long recording, through the
product's own loop: detector, tracker, rule, database, saved clips and vision model. Here a possible fall
comes every quarter of a minute, so an hour of this is more work than a home gives it in months. It is not
an hour of waiting: that a camera is still watched after days has to be tried with a camera.

    python experiments/soak.py --minutes 60    # minutes of video; about 25 minutes on the GPU
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import tempfile
import time
from pathlib import Path

import psutil
from speed import percentile

from oculyx.app.run import BUFFER_S, load_vision, monitor
from oculyx.bench.cli import filter_clips
from oculyx.bench.runner import environment
from oculyx.bench.schema import load_suite
from oculyx.core.config import OculyxConfig
from oculyx.core.shared import Shared
from oculyx.core.types import Frame
from oculyx.memory.store import EventStore
from oculyx.perceive.detectors import RFDetrDetector
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.source import video_frames
from oculyx.perceive.tracking import IoUTracker
from oculyx.reason.transformers_reasoner import TransformersReasoner

RECORD = Path("bench/records/soak.json")
CFG = OculyxConfig()


class Endless:
    """The clips as one recording without an end."""

    live, name, target_fps, reconnects, ended = False, "endless.mp4", CFG.camera.fps, 0, "complete"

    def __init__(self, paths: list[Path]) -> None:
        self.paths = paths

    def frames(self):
        index, now = 0, 0.0
        while True:
            for path in self.paths:
                began = now
                for f in video_frames(path, "x", target_fps=CFG.camera.fps, max_side=CFG.camera.max_side):
                    now, index = began + f.ts, index + 1
                    yield Frame("x", index, now, f.image)
                now += 1 / CFG.camera.fps


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--minutes", type=float, default=60)
    parser.add_argument("--every", type=float, default=5, help="minutes of video between two rows")
    args = parser.parse_args()
    import torch

    env, clips = environment(), filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    process, samples, took = psutil.Process(), [], []
    began = time.perf_counter()
    with tempfile.TemporaryDirectory() as folder:
        events = Path(folder)
        store = EventStore(events / "oculyx.db")
        detector = RFDetrDetector(CFG.detector.size, CFG.detector.threshold)
        reasoner = Shared(TransformersReasoner)
        load_vision(reasoner)
        pipeline = PerceivePipeline(detector, IoUTracker(), [FallRule()], buffer_s=BUFFER_S)

        def look(frame: Frame, *_) -> None:
            took.append(pipeline.stats.per_frame_ms[-1])
            if frame.ts < len(samples) * args.every * 60:
                return
            info = process.memory_info()
            samples.append(
                {
                    "video_min": round(frame.ts / 60, 1),
                    "real_min": round((time.perf_counter() - began) / 60, 1),
                    "incidents": len(store.incidents(limit=-1)),
                    "ram_mb": info.rss >> 20,
                    "private_mb": info.vms >> 20,
                    "gpu_mb": torch.cuda.memory_allocated() >> 20,
                    "handles": process.num_handles()
                    if hasattr(process, "num_handles")
                    else process.num_fds(),
                    "threads": process.num_threads(),
                    "frame_ms_p50": round(percentile(took, 0.5), 1),
                    "store_kb": (events / "oculyx.db").stat().st_size >> 10,
                }
            )
            took.clear()
            print(samples[-1], flush=True)

        source = Endless([c.path for c in clips])
        report = monitor(
            source, pipeline, store, events / "evidence", reasoner,
            vision=CFG.vision, max_seconds=args.minutes * 60, notify=lambda _: None, on_frame=look,
        )  # fmt: skip
        rows = store.incidents(limit=-1)
        end = {
            "incidents": len(rows),
            "verdicts": {
                v: sum(r.verification == v for r in rows) for v in sorted({r.verification for r in rows})
            },
            "without_picture_or_clip": sum(not (r.keyframe and r.clip) for r in rows),
            "without_description": sum(not r.description for r in rows),
            "pictures": report.frames,
        }
        deleted = store.purge(time.time() + 1e9, events / "evidence")
        store.close()
        db = sqlite3.connect(events / "oculyx.db")
        end["database_check"] = db.execute("PRAGMA integrity_check").fetchone()[0]
        db.close()
        end |= {"deleted": deleted, "files_left": len(list((events / "evidence").glob("*")))}
        print(end)
        reasoner.close()
        detector.close()
    record = {
        "schema": "oculyx.soak/1",
        "env": env,
        "minutes": args.minutes,
        "samples": samples,
        "end": end,
    }
    RECORD.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"record: {RECORD}")


if __name__ == "__main__":
    main()
