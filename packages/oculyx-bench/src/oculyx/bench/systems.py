"""Systems under test. A system turns one clip into alerts.

`ToyEventBaseline` is a few dozen lines of OpenCV background subtraction. It exists so the
harness has something real to measure end to end and so CI can catch harness regressions.
It is not a candidate for the product; real systems arrive in P2 and P3.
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


class ToyEventBaseline:
    name = "toy-bgsub"

    WARMUP_FRAMES = 20
    DIFF_THRESHOLD = 25
    MIN_BLOB_AREA = 60
    CONFIRM_FRAMES = 5
    ABSENT_FRAMES_FOR_NEW_VISIT = 30
    FIRE_PIXELS = 80
    FIRE_FRAMES = 10
    LYING_FRAMES = 10

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        preds: list[Prediction] = []
        warmup: list[np.ndarray] = []
        background: np.ndarray | None = None

        present_run = 0
        absent_run = self.ABSENT_FRAMES_FOR_NEW_VISIT  # start as "nobody was here"
        announced_visit = False
        fire_run = 0
        fire_announced = False
        lying_run = 0
        fall_announced = False
        tall_seen_at: deque[float] = deque(maxlen=40)  # recent frames in which the blob was tall

        for t, frame in iter_frames(clip.path):
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
            if background is None:
                warmup.append(gray)
                if len(warmup) >= self.WARMUP_FRAMES:
                    background = np.median(np.stack(warmup), axis=0)
                continue

            gain = float(np.median(gray - background))  # ignore global brightness shifts
            moving = np.abs(gray - gain - background) > self.DIFF_THRESHOLD

            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
            fire = (hue >= 5) & (hue <= 25) & (sat > 150) & (val > 180)
            fire_run = fire_run + 1 if int(fire.sum()) >= self.FIRE_PIXELS else 0
            if fire_run >= self.FIRE_FRAMES and not fire_announced:
                preds.append(Prediction("fire", t))
                fire_announced = True

            fire_zone = cv2.dilate(fire.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2)
            person_mask = moving & ~fire_zone.astype(bool)
            blob = self._largest_blob(person_mask)
            if blob is None:
                present_run, absent_run = 0, absent_run + 1
                lying_run = 0
                if absent_run >= self.ABSENT_FRAMES_FOR_NEW_VISIT:
                    announced_visit, fall_announced = False, False
                continue

            present_run, absent_run = present_run + 1, 0
            if present_run >= self.CONFIRM_FRAMES and not announced_visit:
                preds.append(Prediction("intrusion", t))
                announced_visit = True

            _, _, w, h = blob
            if h >= 2 * w:
                tall_seen_at.append(t)
            lying_run = lying_run + 1 if w >= 1.5 * h else 0
            was_tall_recently = any(t - s <= 4.0 for s in tall_seen_at)
            if lying_run >= self.LYING_FRAMES and was_tall_recently and not fall_announced:
                preds.append(Prediction("fall", t))
                fall_announced = True
        return preds

    def _largest_blob(self, mask: np.ndarray) -> tuple[int, int, int, int] | None:
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        best = None
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if area >= self.MIN_BLOB_AREA and (best is None or area > best[4]):
                best = (x, y, w, h, area)
        return None if best is None else best[:4]
