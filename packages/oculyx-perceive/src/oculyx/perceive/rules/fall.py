"""Bounding-box fall rule: a person's box collapses, then stays low and still.

This is deliberately the cheap first stage. Box geometry cannot tell a fall from sitting down fast,
lying down on purpose or bending over, so the rule is tuned for recall and the reasoner (VLM) is the
stage that confirms or rejects. Its false-alert rate is measured, not assumed (see BENCHMARKS.md).

A fall candidate needs all three:
  1. DROP    in a short window the box lost height (or flipped from tall to wide) quickly;
  2. LOW     afterwards the box is wide (width/height >= `lying_aspect`);
  3. STILL   it then barely moves for `still_s` seconds.
`ts_start` is the moment the drop began, so alert delay is measured from the start of the fall.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from oculyx.core.types import EventCandidate, EventKind, Frame, Track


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


@dataclass
class _Sample:
    ts: float
    cx: float
    cy: float
    w: float
    h: float


class FallRule:
    name = "fall-bbox"

    def __init__(self, config: FallConfig | None = None) -> None:
        self.cfg = config or FallConfig()
        self._history: dict[int, deque[_Sample]] = {}
        self._drop_started: dict[int, float] = {}
        self._drop_height: dict[int, float] = {}  # upright height just before the drop, for recovery
        self._low_since: dict[int, float] = {}
        self._last_emit: dict[int, float] = {}

    def update(self, frame: Frame, tracks: Sequence[Track]) -> list[EventCandidate]:
        out: list[EventCandidate] = []
        live = set()
        for tr in tracks:
            if tr.detection.label != "person":
                continue
            live.add(tr.track_id)
            cand = self._update_track(frame, tr)
            if cand is not None:
                out.append(cand)
        for tid in list(self._history):
            if tid not in live and frame.ts - self._history[tid][-1].ts > self.cfg.history_s:
                for d in (
                    self._history,
                    self._drop_started,
                    self._drop_height,
                    self._low_since,
                    self._last_emit,
                ):
                    d.pop(tid, None)
        return out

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
        if aspect < cfg.lying_aspect:
            self._low_since.pop(tr.track_id, None)
        else:
            self._low_since.setdefault(tr.track_id, s.ts)

        # DROP: compare against the tallest recent upright box inside the window. Height must fall
        # a lot inside `window_s`, or the box must flip from upright to lying inside the shorter
        # `flip_window_s`; a slow, deliberate lie-down changes too gradually to satisfy either.
        recent = [x for x in hist if s.ts - x.ts <= cfg.window_s]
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
                self._drop_height[tr.track_id] = ref.h
        # A drop is only valid for a short time; otherwise it is stale context.
        started = self._drop_started.get(tr.track_id)
        if started is not None and s.ts - started > cfg.window_s + cfg.still_s + 2.0:
            self._drop_started.pop(tr.track_id, None)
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

        last = self._last_emit.get(tr.track_id)
        if last is not None and s.ts - last < cfg.cooldown_s:
            return None
        self._last_emit[tr.track_id] = s.ts
        self._drop_started.pop(tr.track_id, None)
        return EventCandidate(
            camera_id=frame.camera_id,
            kind=EventKind.FALL,
            ts_start=started,
            ts_detect=s.ts,
            confidence=min(1.0, 0.5 + 0.5 * min(1.0, aspect / 2.0)),
            evidence={
                "aspect": round(aspect, 2),
                "height_px": round(s.h, 1),
                "upright_height_px": round(self._drop_height.get(tr.track_id, 0.0), 1),
                "rule": self.name,
            },
            track_ids=(tr.track_id,),
        )
