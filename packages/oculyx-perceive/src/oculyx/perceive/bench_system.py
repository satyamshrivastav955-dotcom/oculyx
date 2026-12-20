"""Perception as a benchmark system, with a detection cache.

The detector is by far the most expensive stage, and rule tuning needs many runs, so detections are
cached per (clip, detector, analysis settings). Rules and tracking then replay from the cache in
seconds. The cache key covers everything that changes detector output; delete `data/cache/` to
force a recompute.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import cv2
import numpy as np

from oculyx.core.interfaces import Detector
from oculyx.core.types import Detection, EventCandidate, Frame, Track, as_box
from oculyx.perceive.rules.fall import FallConfig, FallRule
from oculyx.perceive.source import video_frames
from oculyx.perceive.tracking import IoUTracker

if TYPE_CHECKING:  # the benchmark package is not installed with the product
    from oculyx.bench.schema import ClipRecord, Prediction


Rows = list[tuple[float, list[Detection]]]  # time in seconds, and who was seen


@dataclass(frozen=True)
class AnalysisSettings:
    target_fps: float = 10.0
    max_side: int = 640


@cache  # opening a video takes far longer than replaying its detections
def blank_image(clip_path: Path, settings: AnalysisSettings) -> np.ndarray:
    """A black picture of the analysed size: cached replays have no pixels, but rules use the size."""
    cap = cv2.VideoCapture(str(clip_path))
    w, h = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    cap.release()
    if not w or not h:
        raise OSError(f"cannot read the picture size of {clip_path}")
    scale = min(1.0, settings.max_side / max(w, h))
    return np.zeros((round(h * scale), round(w * scale), 3), dtype=np.uint8)


class DetectionCache:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, clip_path: Path, detector_key: str, settings: AnalysisSettings) -> Path:
        st = clip_path.stat()
        ident = json.dumps(
            [str(clip_path.resolve()), st.st_size, int(st.st_mtime), detector_key, asdict(settings)]
        )
        digest = hashlib.sha256(ident.encode()).hexdigest()[:20]
        return self.root / detector_key / f"{clip_path.stem}-{digest}.npz"

    def get_or_compute(
        self,
        clip_path: Path,
        detector_key: str,
        settings: AnalysisSettings,
        make_detector: Callable[[], Detector],
    ) -> Rows:
        path = self._path(clip_path, detector_key, settings)
        if path.exists():
            return _load(path)
        detector = make_detector()
        out = []
        for frame in video_frames(
            clip_path, "cache", target_fps=settings.target_fps, max_side=settings.max_side
        ):
            out.append((frame.ts, detector.detect(frame)))
        _save(path, out)
        return out


def _save(path: Path, rows: Rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = np.array([t for t, _ in rows], dtype=np.float64)
    counts = np.array([len(d) for _, d in rows], dtype=np.int32)
    boxes = np.array([d.box for _, ds in rows for d in ds], dtype=np.float32).reshape(-1, 4)
    scores = np.array([d.score for _, ds in rows for d in ds], dtype=np.float32)
    tmp = path.with_suffix(".tmp.npz")
    np.savez(tmp, ts=ts, counts=counts, boxes=boxes, scores=scores)
    tmp.replace(path)


def _load(path: Path) -> Rows:
    with np.load(path) as z:
        ts, counts, boxes, scores = z["ts"], z["counts"], z["boxes"], z["scores"]
    rows, i = [], 0
    for t, n in zip(ts, counts, strict=True):
        dets = [Detection("person", float(scores[j]), as_box(boxes[j])) for j in range(i, i + n)]
        rows.append((float(t), dets))
        i += n
    return rows


class PerceiveFallSystem:
    """Detector -> ByteTrack -> FallRule, scored as alerts. `alert_time_s` is when the rule fires."""

    def __init__(
        self,
        detector_size: str = "nano",
        threshold: float = 0.4,
        settings: AnalysisSettings | None = None,
        cache_root: Path = Path("data/cache/detections"),
        rule_config: FallConfig | None = None,
    ) -> None:
        self.settings = settings or AnalysisSettings()
        self.detector_size, self.threshold = detector_size, threshold
        self.detector_key = f"rfdetr-{detector_size}-t{threshold}"
        self.cache = DetectionCache(cache_root)
        self.rule_config = rule_config
        self.name = f"fall-bbox-v2+{self.detector_key}@{self.settings.target_fps:g}fps"
        self._detector: Detector | None = None

    def _make_detector(self) -> Detector:
        if self._detector is None:
            from oculyx.perceive.detectors import RFDetrDetector

            self._detector = RFDetrDetector(self.detector_size, self.threshold)
        return self._detector

    def detections(self, clip: ClipRecord) -> Rows:
        return self.cache.get_or_compute(clip.path, self.detector_key, self.settings, self._make_detector)

    def replay(
        self, clip: ClipRecord, rows: Rows | None = None
    ) -> Iterator[tuple[Frame, list[Track], list[EventCandidate]]]:
        """Track people and apply the rule to saved detections, or to changed ones. Pictures are blank."""
        tracker, rule = IoUTracker(), FallRule(self.rule_config)
        blank = blank_image(clip.path, self.settings)
        for i, (ts, found) in enumerate(self.detections(clip) if rows is None else rows):
            frame, tracks = Frame(clip.camera_id, i, ts, blank), tracker.update(found, ts)
            yield frame, tracks, rule.update(frame, tracks)

    def candidates(self, clip: ClipRecord) -> list[EventCandidate]:
        return [c for _, _, found in self.replay(clip) for c in found]

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        from oculyx.bench.schema import Prediction

        return [Prediction("fall", c.ts_detect, c.confidence) for c in self.candidates(clip)]
