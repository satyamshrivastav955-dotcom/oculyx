"""Tracker backends behind the `Tracker` protocol.

`IoUTracker` follows ByteTrack's main idea without its dependencies: associate high-confidence
detections first, then give unmatched tracks a second chance with low-confidence detections (people
partly hidden or mid-fall often score low). Boxes are predicted forward with a constant-velocity
model, matched by IoU with the Hungarian algorithm, and a lost track survives `max_lost_s` seconds
so a brief occlusion does not create a new identity. Track ids are per camera and carry no identity
of a person (see D-003).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from oculyx.core.types import Detection, Track, as_box


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU between boxes a (N,4) and b (M,4) in xyxy."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), dtype=np.float32)
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    iou: np.ndarray = np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0).astype(np.float32)
    return iou


@dataclass
class _State:
    track_id: int
    box: np.ndarray  # xyxy
    velocity: np.ndarray  # per second, xyxy
    last_ts: float
    age: int
    hits: int
    score: float
    points: np.ndarray | None = None  # of the body, in the picture in which the box was found

    def predicted(self, ts: float) -> np.ndarray:
        moved: np.ndarray = self.box + self.velocity * (ts - self.last_ts)
        return moved


class IoUTracker:
    def __init__(
        self,
        high_thresh: float = 0.5,
        low_thresh: float = 0.15,
        match_iou: float = 0.3,
        max_lost_s: float = 2.0,
        min_hits: int = 2,
    ) -> None:
        self.high_thresh, self.low_thresh = high_thresh, low_thresh
        self.match_iou, self.max_lost_s, self.min_hits = match_iou, max_lost_s, min_hits
        self._tracks: list[_State] = []
        self._next_id = 1

    def _associate(self, tracks: list[_State], boxes: np.ndarray, ts: float) -> list[tuple[int, int]]:
        from scipy.optimize import linear_sum_assignment

        if not tracks or len(boxes) == 0:
            return []
        pred = np.stack([t.predicted(ts) for t in tracks])
        iou = iou_matrix(pred, boxes)
        rows, cols = linear_sum_assignment(-iou)
        return [(r, c) for r, c in zip(rows, cols, strict=True) if iou[r, c] >= self.match_iou]

    def update(self, detections: Sequence[Detection], ts: float) -> list[Track]:
        dets = [d for d in detections if d.score >= self.low_thresh]
        high = [d for d in dets if d.score >= self.high_thresh]
        low = [d for d in dets if d.score < self.high_thresh]
        updated: set[int] = set()

        def apply(track: _State, det: Detection) -> None:
            box = np.array(det.box, dtype=np.float64)
            dt = ts - track.last_ts
            if dt > 0:
                track.velocity = 0.5 * track.velocity + 0.5 * (box - track.box) / dt
            track.box, track.last_ts, track.score, track.points = box, ts, det.score, det.points
            track.age += 1
            track.hits += 1
            updated.add(track.track_id)

        # Stage 1: high-confidence detections against all live tracks.
        high_boxes = np.array([d.box for d in high], dtype=np.float64).reshape(-1, 4)
        pairs = self._associate(self._tracks, high_boxes, ts)
        for r, c in pairs:
            apply(self._tracks[r], high[c])
        unmatched_high = [high[c] for c in range(len(high)) if c not in {c for _, c in pairs}]

        # Stage 2: low-confidence detections only rescue tracks that were left unmatched.
        remaining = [t for t in self._tracks if t.track_id not in updated]
        low_boxes = np.array([d.box for d in low], dtype=np.float64).reshape(-1, 4)
        for r, c in self._associate(remaining, low_boxes, ts):
            apply(remaining[r], low[c])

        # New tracks only from unmatched high-confidence detections.
        for det in unmatched_high:
            state = _State(
                self._next_id,
                np.array(det.box, dtype=np.float64),
                np.zeros(4),
                ts,
                1,
                1,
                det.score,
                det.points,
            )
            self._next_id += 1
            self._tracks.append(state)
            updated.add(state.track_id)

        self._tracks = [t for t in self._tracks if ts - t.last_ts <= self.max_lost_s]
        out = []
        for t in self._tracks:
            if t.track_id in updated and t.hits >= self.min_hits:
                found = Detection("person", t.score, as_box(t.box), t.points)
                out.append(Track(t.track_id, found, t.age, ts))
        return out
