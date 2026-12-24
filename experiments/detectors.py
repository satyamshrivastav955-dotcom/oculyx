"""Which size of the person detector is worth its time?

The three RF-DETR sizes with a permissive licence look at every development clip, and the same tracker and
fall rule use what they find. Time and memory are measured on the same 200 pictures.

    python experiments/detectors.py    # about 10 minutes on the GPU; detections are cached
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from speed import Camera, typical

from oculyx.bench.cli import filter_clips
from oculyx.bench.metrics import ClipOutcome, compute_metrics
from oculyx.bench.rule_system import RuleSystem
from oculyx.bench.runner import environment
from oculyx.bench.schema import load_suite
from oculyx.core.config import OculyxConfig
from oculyx.perceive.detectors import RFDetrDetector

RECORD = Path("bench/records/detector-size-dev.json")


def cost(system: RuleSystem, camera: Camera) -> dict:
    import torch

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    detector = system._make_detector()
    for i in range(20):
        detector.detect(camera.frame(i, 0.0))
    took = []
    for i in range(200):
        t = time.perf_counter()
        detector.detect(camera.frame(i, 0.0))
        took.append(1000 * (time.perf_counter() - t))
    return {**typical(took), "gpu_peak_mb": torch.cuda.max_memory_reserved() >> 20}


def main() -> None:
    env, clips = environment(), filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    camera, threshold, rows = Camera(), OculyxConfig().detector.threshold, []
    for size in RFDetrDetector.SIZES:
        system = RuleSystem(size, threshold)
        row = {"size": size, **cost(system, camera)}
        system.prepare(clips)
        seen = [any(d.score >= 0.5 for d in found) for c in clips for _, found in system.seen(c).rows]
        m = compute_metrics([ClipOutcome(c, tuple(system.process_clip(c))) for c in clips])["overall"]
        row |= {"person_seen": sum(seen) / len(seen), "found": m["tp"], "false": m["fp"]}
        rows.append(row)
        print(row, flush=True)
        system._detector.close()
    record = {
        "schema": "oculyx.detectors/1",
        "suite": "gmdcsa24[!subject=4]",
        "env": env,
        "threshold": threshold,
        "falls": sum(bool(c.events) for c in clips),
        "rows": rows,
    }
    RECORD.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"record: {RECORD}")


if __name__ == "__main__":
    main()
