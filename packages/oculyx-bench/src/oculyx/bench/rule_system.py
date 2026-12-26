"""The product's detector, tracker and fall rules as a system under test, with saved detections.

The detector takes by far the most time and trying a rule needs many runs, so detections are saved for each
clip, detector and analysis setting. Tracker and rule then replay them in seconds, without opening the videos.
The key covers everything that changes the detector's output; delete `data/cache/` to compute them again.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Any, TypeVar

import numpy as np

from oculyx.bench.schema import ClipRecord, Prediction
from oculyx.core.interfaces import Detector, EventRule
from oculyx.core.types import Detection, EventCandidate, Frame, Track, as_box
from oculyx.perceive.rules import fall_rules
from oculyx.perceive.source import video_frames
from oculyx.perceive.tracking import IoUTracker

Rows = list[tuple[float, list[Detection]]]  # time in seconds, and who was seen
T = TypeVar("T")
R = TypeVar("R")


def ahead(work: Callable[[T], R], items: Iterable[T], threads: int = 3) -> Iterator[R]:
    """The result of `work` for each item, in order. The next ones are prepared by other threads meanwhile, so
    that a model never waits for a video to be read, and never more than a few videos are in memory."""
    with ThreadPoolExecutor(threads) as pool:
        left = iter(items)
        waiting = deque(pool.submit(work, item) for item in islice(left, threads))
        while waiting:
            result = waiting.popleft().result()
            waiting.extend(pool.submit(work, item) for item in islice(left, 1))
            yield result


@dataclass(frozen=True)
class AnalysisSettings:
    target_fps: float = 10.0
    max_side: int = 640


@dataclass(frozen=True)
class Seen:
    rows: Rows
    shape: tuple[int, int]  # height and width of the analysed pictures

    @property
    def blank(self) -> np.ndarray:
        """A black picture: a replay has no pixels, but the rule uses their number."""
        return np.zeros((*self.shape, 3), dtype=np.uint8)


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
    ) -> Seen:
        path = self._path(clip_path, detector_key, settings)
        if not path.exists():
            self.compute([clip_path], detector_key, settings, make_detector)
        return _load(path)

    def compute(
        self,
        clip_paths: list[Path],
        detector_key: str,
        settings: AnalysisSettings,
        make_detector: Callable[[], Detector],
        change: Callable[[np.ndarray], np.ndarray] = lambda image: image,
    ) -> None:
        """Save the detections of every clip that has none yet, in pictures that `change` may alter first."""

        def read(clip_path: Path) -> tuple[Path, list[Frame]]:
            frames = video_frames(
                clip_path, "cache", target_fps=settings.target_fps, max_side=settings.max_side
            )
            return clip_path, [replace(f, image=change(f.image)) for f in frames]

        missing = [p for p in clip_paths if not self._path(p, detector_key, settings).exists()]
        for clip_path, frames in ahead(read, missing):
            if not frames:
                raise OSError(f"no readable pictures in {clip_path}")
            detector = make_detector()
            rows = [(f.ts, detector.detect(f)) for f in frames]
            _save(self._path(clip_path, detector_key, settings), Seen(rows, frames[0].image.shape[:2]))


def _save(path: Path, seen: Seen) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = seen.rows
    ts = np.array([t for t, _ in rows], dtype=np.float64)
    counts = np.array([len(d) for _, d in rows], dtype=np.int32)
    boxes = np.array([d.box for _, ds in rows for d in ds], dtype=np.float32).reshape(-1, 4)
    scores = np.array([d.score for _, ds in rows for d in ds], dtype=np.float32)
    points = [d.points for _, ds in rows for d in ds if d.points is not None]
    more: dict[str, Any] = {"points": np.stack(points)} if points else {}
    tmp = path.with_suffix(".tmp.npz")
    np.savez(tmp, ts=ts, counts=counts, boxes=boxes, scores=scores, shape=seen.shape, **more)
    tmp.replace(path)


def _load(path: Path) -> Seen:
    with np.load(path) as z:
        ts, counts, boxes, scores = z["ts"], z["counts"], z["boxes"], z["scores"]
        height, width = z["shape"]
        points = z["points"] if "points" in z else [None] * len(boxes)
    rows, i = [], 0
    for t, n in zip(ts, counts, strict=True):
        dets = [Detection("person", float(scores[j]), as_box(boxes[j]), points[j]) for j in range(i, i + n)]
        rows.append((float(t), dets))
        i += n
    return Seen(rows, (int(height), int(width)))


SAME_FALL_S = 8.0


def same_fall(first: EventCandidate, second: EventCandidate) -> bool:
    """Whether another rule reported what `first` had reported already."""
    another = first.evidence.get("rule") != second.evidence.get("rule")
    return another and second.ts_detect - first.ts_detect < SAME_FALL_S


def one_per_fall(reported: Iterable[EventCandidate]) -> list[EventCandidate]:
    kept: list[EventCandidate] = []
    for cand in reported:
        if not any(same_fall(k, cand) for k in kept):
            kept.append(cand)
    return kept


class RuleSystem:
    """Every fall that a rule reports is an alert, at the time at which it is first reported."""

    def __init__(
        self,
        detector_size: str = "nano",
        threshold: float = 0.4,
        settings: AnalysisSettings | None = None,
        cache_root: Path = Path("data/cache/detections"),
        rules: Callable[[], Sequence[EventRule]] = fall_rules,
    ) -> None:
        self.settings = settings or AnalysisSettings()
        self.detector_size, self.threshold = detector_size, threshold
        self.detector_key = f"rfdetr-{detector_size}-t{threshold}"
        self.cache = DetectionCache(cache_root)
        self.rules = rules
        names = [r.name for r in rules()][: 2 if detector_size == "pose" else 1]
        self.name = f"{'+'.join(names)}+{self.detector_key}@{self.settings.target_fps:g}fps"
        self._detector: Detector | None = None

    def _make_detector(self) -> Detector:
        if self._detector is None:
            from oculyx.perceive.detectors import RFDetrDetector

            self._detector = RFDetrDetector(self.detector_size, self.threshold)
        return self._detector

    def prepare(self, clips: list[ClipRecord]) -> None:
        """Let the detector see all clips. Much faster than one by one."""
        self.cache.compute([c.path for c in clips], self.detector_key, self.settings, self._make_detector)

    def seen(self, clip: ClipRecord) -> Seen:
        return self.cache.get_or_compute(clip.path, self.detector_key, self.settings, self._make_detector)

    def replay(
        self, clip: ClipRecord, rows: Rows | None = None
    ) -> Iterator[tuple[Frame, list[Track], list[EventCandidate]]]:
        """Track people and apply the rules to saved detections, or to changed ones. Pictures are blank."""
        tracker, rules, seen = IoUTracker(), self.rules(), self.seen(clip)
        blank = seen.blank
        for i, (ts, found) in enumerate(seen.rows if rows is None else rows):
            frame, tracks = Frame(clip.camera_id, i, ts, blank), tracker.update(found, ts)
            yield frame, tracks, [c for rule in rules for c in rule.update(frame, tracks)]

    def candidates(self, clip: ClipRecord) -> list[EventCandidate]:
        return [c for _, _, found in self.replay(clip) for c in found]

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        return [Prediction("fall", c.ts_detect, c.confidence) for c in one_per_fall(self.candidates(clip))]
