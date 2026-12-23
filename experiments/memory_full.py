"""What becomes of a check when the graphics card is full?

Two cases. Another program takes nearly all of the card, as a game would: Windows then moves graphics memory
to main memory and reports no error. Or Oculyx itself reaches the limit that it sets for its own share. In
both, the check has to end, and the next one has to work again.

    python experiments/memory_full.py    # about a minute on the GPU
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from pathlib import Path

from oculyx.bench.runner import environment
from oculyx.core.config import VisionConfig
from oculyx.core.types import EventCandidate, EventKind, Frame
from oculyx.perceive.source import video_frames
from oculyx.reason.transformers_reasoner import TransformersReasoner

RECORD = Path("bench/records/memory-full.json")
VIDEO = Path("data/suites/gmdcsa24/media/Subject 1/Fall/05.mp4")
LEAVE_MB = 250  # less than a check needs, and little enough to move that the computer stays usable
OTHER_PROGRAM = """
import sys, torch
free = torch.cuda.mem_get_info()[0]
taken = torch.ones(max(0, free - (int(sys.argv[1]) << 20)), dtype=torch.uint8, device="cuda")
print(taken.numel() >> 20, flush=True)
sys.stdin.read()
"""


def main() -> None:
    env = environment()
    import torch

    model = TransformersReasoner()
    clip: list[Frame] = [f for f in video_frames(VIDEO, "x", target_fps=10, max_side=640) if f.ts <= 4.0]
    fall, rows = EventCandidate("x", EventKind.FALL, 1.9, 3.5, 1.0), []

    def check(situation: str, taken_mb: int = 0) -> None:
        answers = [model.assess(fall, clip) for _ in range(3)]
        rows.append(
            {
                "situation": situation,
                "taken_by_others_mb": taken_mb,
                "seconds": round(statistics.median(a.latency_s for a in answers), 2),
                "score": answers[-1].probability,
                "verdict": VisionConfig().judge(answers[-1].probability),
                "note": answers[-1].note,
            }
        )
        print(rows[-1], flush=True)

    model.assess(fall, clip)  # the first check of a run also prepares the card
    check("card free")

    other = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", OTHER_PROGRAM, str(LEAVE_MB)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    assert other.stdout is not None
    taken = int(other.stdout.readline())
    check("card filled by another program", taken)
    other.communicate("")
    check("that program closed")

    total = torch.cuda.get_device_properties(0).total_memory
    model._free()
    torch.cuda.set_per_process_memory_fraction((torch.cuda.memory_reserved() + (100 << 20)) / total)
    check("Oculyx at its own limit")
    torch.cuda.set_per_process_memory_fraction(0.9)
    check("limit back to normal")

    model.close()
    record = {"schema": "oculyx.memory-full/1", "env": env, "leave_mb": LEAVE_MB, "rows": rows}
    RECORD.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"record: {RECORD}")


if __name__ == "__main__":
    main()
