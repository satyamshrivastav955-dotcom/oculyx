"""Bounding-box fall rule: a person's box collapses, then stays low and still.

This is deliberately the cheap first stage. Box geometry cannot tell a fall from sitting down fast,
lying down on purpose or bending over, so the rule is tuned for recall and the reasoner (VLM) is the
stage that confirms or rejects. Its false-alert rate is measured, not assumed (see BENCHMARKS.md).

A fall candidate needs all three:
  1. DROP    in a short window the box lost height, flipped from tall to wide, or its top edge came
             down by a good part of the body's length (falls that start seated or leaning);
  2. LOW     afterwards the box is wide (width/height >= `lying_aspect`), or the head is about where the
             feet were: someone who falls towards the camera lies lengthwise in the picture, and their box
             stays as tall as if they were standing;
  3. STILL   it then barely moves for `still_s` seconds.
Someone who drops and then disappears inside the picture is also a candidate, because detectors often
fail on people lying down. `ts_start` is the moment the drop began, so alert delay is measured from the
start of the fall.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from oculyx.core.types import EventCandidate, EventKind, Frame, Track

UNSEEN_S = 0.75  # a longer gap means out of sight; at 2 pictures a second, the usual gap is 0.5 s


@dataclass(frozen=True)
class FallConfig:
    window_s: float = 1.2  # how far back a "standing" reference may be
    flip_window_s: float = 0.7  # an upright-to-lying flip must happen this fast
    drop_ratio: float = 0.65  # height_now / height_reference at or below this counts as a drop
    standing_aspect: float = 0.9  # width/height at or below this counts as upright
    lying_aspect: float = 1.1  # width/height at or above this counts as lying
    still_s: float = 0.8  # how long the box must stay low and still
    still_move_frac: float = 0.25  # max centre movement during still_s, as a fraction of box height
    cooldown_s: float = 8.0
    min_track_age: int = 5
    history_s: float = 4.0
    handover_s: float = 2.0  # a new track may continue a nearby one lost this recently; 0 = off
    slump_frac: float = 0.3  # top edge fell by this share of the body's length; 0 = off
    head_down_frac: float = 0.75  # the same, but so far that it counts as low in any shape; 0 = off
    vanish_s: float = 1.0  # unseen this long after starting to drop; 0 = off
    edge_margin: float = 0.02  # of the picture; vanishing at its border means leaving, not falling
    region_before_s: float = 1.5  # how much of the time before the drop the reported region covers


@dataclass
class _Sample:
    ts: float
    cx: float
    cy: float
    w: float
    h: float

    @property
    def top(self) -> float:
        return self.cy - self.h / 2

    @property
    def length(self) -> float:
        return max(self.w, self.h)


def _seen_within(hist: Sequence[_Sample], seconds: float) -> list[_Sample]:
    """The last seconds in which the person was seen. Detectors often lose someone in the middle of a fall,
    and the time until they are found again on the floor must not make the fall look slow."""
    out, left = [hist[-1]], seconds
    for i in range(len(hist) - 1, 0, -1):
        gap = hist[i].ts - hist[i - 1].ts
        left -= gap if gap <= UNSEEN_S else 0.0
        if left < -1e-6:
            break
        out.append(hist[i - 1])
    return out


class FallRule:
    name = "fall-bbox-v3"

    def __init__(self, config: FallConfig | None = None) -> None:
        self.cfg = config or FallConfig()
        self._history: dict[int, deque[_Sample]] = {}
        self._drop_started: dict[int, float] = {}
        self._before: dict[int, _Sample] = {}  # just before the drop, to recognise a recovery
        self._head_down: dict[int, float] = {}  # a head at or below this height is down in any shape
        self._low_since: dict[int, float] = {}
        self._last_emit: dict[int, float] = {}

    def update(self, frame: Frame, tracks: Sequence[Track]) -> list[EventCandidate]:
        out: list[EventCandidate] = []
        people = [tr for tr in tracks if tr.detection.label == "person"]
        live = {tr.track_id for tr in people}
        for tr in people:
            if tr.track_id not in self._history:
                self._continue_lost(tr, live, frame.ts)
            cand = self._update_track(frame, tr)
            if cand is not None:
                out.append(cand)
        out.extend(self._vanished(frame, live))
        for tid in list(self._history):
            if tid not in live and frame.ts - self._history[tid][-1].ts > self.cfg.history_s:
                for d in self._state():
                    d.pop(tid, None)
        return out

    def _state(self) -> tuple[dict, ...]:
        return (
            self._history,
            self._drop_started,
            self._before,
            self._head_down,
            self._low_since,
            self._last_emit,
        )

    def _continue_lost(self, tr: Track, live: set[int], ts: float) -> None:
        """Trackers often lose someone mid-fall, when the box changes shape fastest, and start a new
        track on the floor. That track must remember that the person was upright a moment ago."""
        cx, cy = tr.detection.center
        best, best_gap = None, 1.0
        for tid, hist in self._history.items():
            x = hist[-1]
            if tid in live or ts - x.ts > self.cfg.handover_s:
                continue
            size = max(x.w, x.h, tr.detection.width, tr.detection.height, 1.0)
            gap = math.hypot(x.cx - cx, x.cy - cy) / size
            if gap <= best_gap:
                best, best_gap = tid, gap
        if best is not None:
            for d in self._state():
                if best in d:
                    d[tr.track_id] = d.pop(best)

    def _vanished(self, frame: Frame, live: set[int]) -> list[EventCandidate]:
        """The detector may not recognise someone on the floor at all. A person who was dropping fast
        and then disappeared inside the picture is reported, for the reasoner to judge."""
        cfg = self.cfg
        out: list[EventCandidate] = []
        if not cfg.vanish_s:
            return out
        height, width = frame.image.shape[:2]
        for tid, started in list(self._drop_started.items()):
            x = self._history[tid][-1]
            if tid in live or frame.ts - x.ts < cfg.vanish_s:
                continue
            del self._drop_started[tid]
            was_down = self._head_down.pop(tid, None) is not None  # then it was no longer dropping
            left, right = x.cx - x.w / 2, x.cx + x.w / 2
            leaving = left <= cfg.edge_margin * width or right >= (1 - cfg.edge_margin) * width
            too_long_ago = x.ts - started > cfg.window_s and not was_down
            if leaving or too_long_ago or self._cooling(tid, frame.ts):
                continue
            out.append(self._emit(frame, tid, started, x, 0.5, "vanished"))
        return out

    def _region(self, frame: Frame, tid: int, started: float) -> tuple[float, float, float, float]:
        """Everywhere the person was during the event, as fractions of the picture."""
        h, w = frame.image.shape[:2]
        seen = [x for x in self._history[tid] if x.ts >= started - self.cfg.region_before_s]
        x1, x2 = min(x.cx - x.w / 2 for x in seen) / w, max(x.cx + x.w / 2 for x in seen) / w
        y1, y2 = min(x.cy - x.h / 2 for x in seen) / h, max(x.cy + x.h / 2 for x in seen) / h
        return max(x1, 0.0), max(y1, 0.0), min(x2, 1.0), min(y2, 1.0)

    def _cooling(self, tid: int, ts: float) -> bool:
        last = self._last_emit.get(tid)
        return last is not None and ts - last < self.cfg.cooldown_s

    def _emit(
        self, frame: Frame, tid: int, started: float, s: _Sample, confidence: float, end: str
    ) -> EventCandidate:
        self._last_emit[tid] = frame.ts
        self._drop_started.pop(tid, None)
        self._head_down.pop(tid, None)
        before = self._before[tid]
        # Someone who is out of sight lies about where a fall towards the camera would have ended.
        head = s.top if end == "still" else before.top + self.cfg.head_down_frac * before.length
        return EventCandidate(
            camera_id=frame.camera_id,
            kind=EventKind.FALL,
            ts_start=started,
            ts_detect=frame.ts,
            confidence=confidence,
            evidence={
                "aspect": round(s.w / max(s.h, 1), 2),
                "height_px": round(s.h, 1),
                "upright_height_px": round(before.h, 1),
                "head_y": round(head, 1),
                "ended": end,
                "rule": self.name,
                "region": self._region(frame, tid, started),
            },
            track_ids=(tid,),
        )

    def _update_track(self, frame: Frame, tr: Track) -> EventCandidate | None:
        cfg = self.cfg
        d = tr.detection
        cx, cy = d.center
        s = _Sample(frame.ts, cx, cy, d.width, d.height)
        hist = self._history.setdefault(tr.track_id, deque())
        hist.append(s)
        while hist and s.ts - hist[0].ts > cfg.history_s:
            hist.popleft()
        if tr.age < cfg.min_track_age or s.h <= 1 or s.w <= 1:
            return None

        aspect = s.w / s.h
        recent = [x for x in hist if s.ts - x.ts <= cfg.window_s]
        # Where the head was, and how long the body is.
        highest = min(_seen_within(hist, cfg.window_s), key=lambda x: x.top)
        fell = s.top - highest.top
        if cfg.head_down_frac and fell >= cfg.head_down_frac * highest.length:
            self._head_down.setdefault(tr.track_id, highest.top + cfg.head_down_frac * highest.length)
        if aspect >= cfg.lying_aspect or s.top >= self._head_down.get(tr.track_id, math.inf):
            self._low_since.setdefault(tr.track_id, s.ts)
        else:
            self._low_since.pop(tr.track_id, None)

        # DROP: compare against the tallest recent upright box inside the window. Height must fall
        # a lot inside `window_s`, or the box must flip from upright to lying inside the shorter
        # `flip_window_s`; a slow, deliberate lie-down changes too gradually to satisfy either.
        upright = [x for x in recent if x.w / max(x.h, 1) <= cfg.standing_aspect]
        if upright and tr.track_id not in self._drop_started:
            ref = max(upright, key=lambda x: x.h)
            flipped = aspect >= cfg.lying_aspect and any(
                x.w / max(x.h, 1) <= cfg.standing_aspect for x in hist if s.ts - x.ts <= cfg.flip_window_s
            )
            if s.h <= cfg.drop_ratio * ref.h or flipped:
                # The fall began when the box last still had (nearly) its full height.
                onset = [x for x in hist if x.h >= 0.9 * ref.h and x.ts <= s.ts]
                self._drop_started[tr.track_id] = onset[-1].ts if onset else ref.ts
                self._before[tr.track_id] = ref
        # SLUMP: someone sitting on the floor or already leaning has no upright box to compare with.
        # Their head still comes down by a good part of their body length. Falling towards the camera, it
        # comes down by nearly all of it.
        slumped = cfg.slump_frac and aspect >= cfg.lying_aspect and fell >= cfg.slump_frac * highest.length
        if (slumped or tr.track_id in self._head_down) and tr.track_id not in self._drop_started:
            onset = [x for x in hist if x.top <= highest.top + 0.1 * highest.length]
            self._drop_started[tr.track_id] = onset[-1].ts
            self._before[tr.track_id] = highest
        # A drop is only valid for a short time; otherwise it is stale context.
        started = self._drop_started.get(tr.track_id)
        if started is not None and s.ts - started > cfg.window_s + cfg.still_s + 2.0:
            self._drop_started.pop(tr.track_id, None)
            self._head_down.pop(tr.track_id, None)
            started = None
        if started is None:
            return None

        # LOW and STILL.
        low_since = self._low_since.get(tr.track_id)
        if low_since is None or s.ts - low_since < cfg.still_s:
            return None
        window = [x for x in hist if x.ts >= s.ts - cfg.still_s]
        if len(window) < 2:
            return None
        move = max(abs(x.cx - window[0].cx) + abs(x.cy - window[0].cy) for x in window)
        if move > cfg.still_move_frac * s.h:
            return None

        if self._cooling(tr.track_id, s.ts):
            return None
        return self._emit(
            frame, tr.track_id, started, s, min(1.0, 0.5 + 0.5 * min(1.0, aspect / 2.0)), "still"
        )
