"""The perception loop: frame -> detect -> track -> rules -> event candidates."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from oculyx.core.interfaces import Detector, EventRule, Tracker
from oculyx.core.types import EventCandidate, Frame, Track


@dataclass
class PerceiveStats:
    frames: int = 0
    detect_s: float = 0.0
    track_s: float = 0.0
    rules_s: float = 0.0
    candidates: int = 0
    per_frame_ms: deque[float] = field(default_factory=lambda: deque(maxlen=20_000))  # bounded: runs for days
    recent_ts: deque[float] = field(default_factory=lambda: deque(maxlen=50))

    def percentile_ms(self, q: float) -> float:
        if not self.per_frame_ms:
            return 0.0
        ordered = sorted(self.per_frame_ms)
        return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]

    def recent_fps(self) -> float:
        """Frames analysed per second of the source's time. Lower than asked for if the computer is slow."""
        span = self.recent_ts[-1] - self.recent_ts[0] if len(self.recent_ts) > 1 else 0.0
        return (len(self.recent_ts) - 1) / span if span > 0 else 0.0


class PerceivePipeline:
    """One camera's perception. Keeps a short ring buffer of recent frames so that when a rule
    fires, the reasoner can be handed the seconds leading up to it."""

    def __init__(
        self,
        detector: Detector,
        tracker: Tracker,
        rules: Sequence[EventRule],
        buffer_s: float = 6.0,
    ) -> None:
        self.detector, self.tracker, self.rules = detector, tracker, list(rules)
        self.buffer_s = buffer_s
        self._ring: deque[Frame] = deque()
        self.stats = PerceiveStats()
        self.tracks: list[Track] = []  # tracks of the latest frame

    def recent_frames(self, since_ts: float, until_ts: float) -> list[Frame]:
        return [f for f in self._ring if since_ts <= f.ts <= until_ts]

    def process(self, frame: Frame) -> list[EventCandidate]:
        t0 = time.perf_counter()
        detections = self.detector.detect(frame)
        t1 = time.perf_counter()
        tracks = self.tracker.update(detections, frame.ts)
        t2 = time.perf_counter()
        self.tracks = tracks
        out: list[EventCandidate] = []
        for rule in self.rules:
            out.extend(rule.update(frame, tracks))
        t3 = time.perf_counter()

        self._ring.append(frame)
        while self._ring and frame.ts - self._ring[0].ts > self.buffer_s:
            self._ring.popleft()

        s = self.stats
        s.frames += 1
        s.detect_s += t1 - t0
        s.track_s += t2 - t1
        s.rules_s += t3 - t2
        s.candidates += len(out)
        s.per_frame_ms.append(1000 * (t3 - t0))
        s.recent_ts.append(frame.ts)
        return out

    def run(self, frames: Iterable[Frame]) -> list[EventCandidate]:
        out: list[EventCandidate] = []
        for frame in frames:
            out.extend(self.process(frame))
        return out
