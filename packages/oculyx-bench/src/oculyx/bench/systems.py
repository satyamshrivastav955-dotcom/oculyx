"""Systems under test. A system turns one clip into alerts.

`ToyFallBaseline` is a few dozen lines of background subtraction. It gives the harness something real to
measure end to end, and lets CI notice when the harness breaks. It is not a candidate for the product, whose
own pipeline is measured as `rule` and `shipped`.
"""

from __future__ import annotations

from collections import deque
from typing import Protocol

import cv2
import numpy as np

from oculyx.bench.clips import iter_frames
from oculyx.bench.schema import ClipRecord, Prediction


class System(Protocol):
    name: str

    def process_clip(self, clip: ClipRecord) -> list[Prediction]: ...


class NullSystem:
    """Never alerts. Recall 0 by construction; a floor for sanity checks."""

    name = "null"

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        return []


class ToyFallBaseline:
    name = "toy-bgsub"

    WARMUP_FRAMES = 20
    DIFF_THRESHOLD = 25
    MIN_BLOB_AREA = 60
    LYING_FRAMES = 10

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        warmup: list[np.ndarray] = []
        background: np.ndarray | None = None
        lying_run = 0
        tall_seen_at: deque[float] = deque(maxlen=40)  # recent frames in which the blob was tall

        for t, frame in iter_frames(clip.path):
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
            if background is None:
                warmup.append(gray)
                if len(warmup) >= self.WARMUP_FRAMES:
                    background = np.median(np.stack(warmup), axis=0)
                continue
            gain = float(np.median(gray - background))  # ignore global brightness shifts
            blob = self._largest_blob(np.abs(gray - gain - background) > self.DIFF_THRESHOLD)
            if blob is None:
                lying_run = 0
                continue
            w, h = blob
            if h >= 2 * w:
                tall_seen_at.append(t)
            lying_run = lying_run + 1 if w >= 1.5 * h else 0
            if lying_run >= self.LYING_FRAMES and any(t - s <= 4.0 for s in tall_seen_at):
                return [Prediction("fall", t)]
        return []

    def _largest_blob(self, mask: np.ndarray) -> tuple[int, int] | None:
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        if n < 2:  # only the background
            return None
        _, _, w, h, area = max((tuple(int(v) for v in row) for row in stats[1:]), key=lambda s: s[4])
        return (w, h) if area >= self.MIN_BLOB_AREA else None
