"""How fast is Oculyx on this computer, and what does watching lose while the vision model is busy?

A development clip is played in a loop as if it came from a camera, through the product's own detector,
tracker and rule, at the product's rate of 10 pictures per second. Takes about three minutes; use the
computer as little as possible meanwhile.

Three things around the program matter as much as the program. A laptop's graphics card runs at a low clock
while it has little to do, so the clock is noted. PyTorch lets a thread for every core wait for work by
spinning, and Windows 11 keeps programs without a visible window on the slowest cores: Oculyx prevents both,
and two parts measure what they would cost.

    python experiments/speed.py
    python experiments/speed.py --detector pose --out bench/records/speed-pose.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import threading
import time
from pathlib import Path

import psutil

from oculyx.bench.runner import environment
from oculyx.core.config import OculyxConfig
from oculyx.core.power import full_speed
from oculyx.core.types import EventCandidate, EventKind, Frame
from oculyx.perceive.detectors import RFDetrDetector
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.rules import fall_rules
from oculyx.perceive.source import video_frames
from oculyx.perceive.tracking import IoUTracker

CLIP = Path("data/suites/gmdcsa24/media/Subject 1/Fall/05.mp4")
CFG = OculyxConfig()


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[round(q * (len(ordered) - 1))]


def typical(took: list[float]) -> dict:
    return {
        "ms_mean": round(statistics.mean(took), 1),
        "ms_p50": round(percentile(took, 0.5), 1),
        "ms_p95": round(percentile(took, 0.95), 1),
    }


def memory() -> dict:
    import torch

    free, total = torch.cuda.mem_get_info()
    return {
        "process_ram_mb": psutil.Process().memory_info().rss >> 20,
        "gpu_peak_mb": torch.cuda.max_memory_reserved() >> 20,  # this program alone
        "gpu_used_mb": (total - free) >> 20,  # everything on this computer, the desktop included
        "gpu_total_mb": total >> 20,
    }


class Camera:
    """The clip's pictures in a loop, with the time each one would arrive."""

    def __init__(self) -> None:
        self.images = [f.image for f in video_frames(CLIP, "x", target_fps=CFG.camera.fps, max_side=640)]

    def frame(self, i: int, ts: float) -> Frame:
        return Frame("x", i, ts, self.images[i % len(self.images)])

    def watch(self, pipeline: PerceivePipeline, until) -> dict:
        """Analyse pictures as they arrive until `until()`; a late picture is skipped, as with a camera."""
        gap, took, start, i, last = 1 / CFG.camera.fps, [], time.perf_counter(), 0, None
        gaps = []
        while not until():
            due = start + i * gap
            now = time.perf_counter()
            if now < due:
                time.sleep(due - now)
            i = max(i + 1, int((time.perf_counter() - start) / gap) + 1)
            t = time.perf_counter()
            pipeline.process(self.frame(i, t - start))
            done = time.perf_counter()
            took.append(1000 * (done - t))
            gaps.append(done - (last or start))
            last = done
        seconds = time.perf_counter() - start
        return {
            "seconds": round(seconds, 1),
            "pictures_per_s": round(len(took) / seconds, 2),
            **typical(took),
            "longest_gap_s": round(max(gaps), 2),
        }


def for_seconds(s: float):
    end = time.perf_counter() + s
    return lambda: time.perf_counter() > end


def processor_time() -> float:
    used = psutil.Process().cpu_times()
    return used.user + used.system


class Meter:
    """Average load and clock of the graphics card, and load of the processor, during the `with` block."""

    def __enter__(self) -> Meter:
        self.gpu, self._stop = [], threading.Event()
        psutil.cpu_percent()
        self._start = time.perf_counter(), processor_time()
        self._thread = threading.Thread(target=self._read)
        self._thread.start()
        return self

    def _read(self) -> None:
        values = "--query-gpu=power.draw,utilization.gpu,clocks.sm"
        query = ["nvidia-smi", values, "--format=csv,noheader,nounits"]
        while not self._stop.wait(0.5):
            text = subprocess.run(query, capture_output=True, text=True, check=False).stdout  # noqa: S603
            self.gpu.append([float(v) for v in text.split(",")])

    def __exit__(self, *_) -> None:
        seconds, used = time.perf_counter() - self._start[0], processor_time() - self._start[1]
        self._stop.set()
        self._thread.join()
        watts, busy, clock = (statistics.mean(v) for v in zip(*self.gpu, strict=True))
        self.load = {"gpu_watts": round(watts, 1), "gpu_percent": round(busy), "gpu_mhz": round(clock)}
        self.load["processor_percent"] = round(psutil.cpu_percent())  # the whole computer
        self.load["cores_busy"] = round(used / seconds, 2)  # this program alone


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out", type=Path, default=Path("bench/records/speed.json"))
    parser.add_argument("--detector", default=CFG.detector.size)
    args = parser.parse_args()
    size = args.detector
    import torch

    from oculyx.reason.transformers_reasoner import TransformersReasoner
    from oculyx.reason.views import ViewConfig

    env, camera, result, usual_threads = environment(), Camera(), {}, torch.get_num_threads()

    def note(name: str, value) -> None:
        result[name] = value
        print(f"{name:28} {value}", flush=True)

    with Meter() as meter:
        time.sleep(5)
    note("computer_before", meter.load)  # what other programs are doing decides whether this is a fair test
    t = time.perf_counter()
    detector = RFDetrDetector(size, CFG.detector.threshold)
    note("detector_load_s", round(time.perf_counter() - t, 1))
    pipeline = PerceivePipeline(detector, IoUTracker(), fall_rules(), buffer_s=8.0)
    for i in range(20):
        pipeline.process(camera.frame(i, i / 10))
    took = []
    with Meter() as meter:
        for i in range(300):
            t = time.perf_counter()
            pipeline.process(camera.frame(i, 2 + i / 10))
            took.append(1000 * (time.perf_counter() - t))
    rate = round(1000 / statistics.mean(took), 1)
    note("as_fast_as_possible", {"pictures_per_s": rate, **typical(took), **meter.load})

    pipeline = PerceivePipeline(detector, IoUTracker(), fall_rules(), buffer_s=8.0)
    with Meter() as meter:
        watching = camera.watch(pipeline, for_seconds(15))
    note("watching", {**watching, **meter.load})
    note("memory_detector", memory())
    torch.set_num_threads(usual_threads)
    with Meter() as meter:
        watching = camera.watch(pipeline, for_seconds(15))
    note("watching_with_usual_threads", {**watching, **meter.load, "threads": usual_threads})
    torch.set_num_threads(1)
    full_speed(False)
    with Meter() as meter:
        watching = camera.watch(pipeline, for_seconds(15))
    note("watching_slowed_down", {**watching, **meter.load})
    full_speed()

    loaded: dict = {}

    def load() -> None:
        t = time.perf_counter()
        view = ViewConfig(frames=CFG.vision.frames)
        loaded["model"] = TransformersReasoner(precision=CFG.vision.precision, view=view)
        loaded["s"] = round(time.perf_counter() - t, 1)

    loader = threading.Thread(target=load)
    loader.start()
    note("watching_while_loading", camera.watch(pipeline, lambda: not loader.is_alive()))
    note("vision_load_s", loaded["s"])
    model = loaded["model"]

    clip = [camera.frame(i, i / 10) for i in range(35)]
    cand = EventCandidate("x", EventKind.FALL, 1.5, 3.0, 1.0)

    def check(n: int, out: dict) -> None:
        a, d = [], []
        for _ in range(n):
            a.append(model.assess(cand, clip).latency_s)
            t = time.perf_counter()
            model.describe(clip)
            d.append(time.perf_counter() - t)
        out.update(verdict_s=round(statistics.median(a), 2), sentence_s=round(statistics.median(d), 2))

    alone: dict = {}
    check(6, alone)
    note("vision_alone", alone)
    busy: dict = {}
    worker = threading.Thread(target=check, args=(8, busy))
    worker.start()
    with Meter() as meter:
        watching = camera.watch(pipeline, lambda: not worker.is_alive())
    note("watching_while_checking", {**watching, **meter.load})
    note("vision_while_watching", busy)
    note("memory_both", memory())
    model.close()
    detector.close()

    torch.set_num_threads(usual_threads)
    t = time.perf_counter()
    cpu = RFDetrDetector(size, CFG.detector.threshold, device="cpu")
    note("cpu_detector_load_s", round(time.perf_counter() - t, 1))
    pipeline = PerceivePipeline(cpu, IoUTracker(), fall_rules(), buffer_s=8.0)
    with Meter() as meter:
        watching = camera.watch(pipeline, for_seconds(12))
    note("watching_on_processor", {**watching, **meter.load})

    record = {"schema": "oculyx.speed/1", "env": env, **result}
    args.out.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"record: {args.out}")


if __name__ == "__main__":
    main()
