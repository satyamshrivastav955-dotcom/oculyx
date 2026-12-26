"""Posture rule: a small network that knows from three seconds of body movement whether somebody is falling.

The outline of a person says little when the camera looks down steeply or a fall is slow. The points of the
body, found by the pose detector, say more. The network was trained on clips of which only the "fall" or
"no fall" of the dataset authors was used; see experiments/posture_model.py. It runs in numpy and works next
to `FallRule`: either may report a possible fall, and neither can silence the other.
"""

from __future__ import annotations

import base64
import json
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from oculyx.core.types import EventCandidate, EventKind, Frame, Track

WEIGHTS = Path(__file__).with_name("posture-v1.json")
STEPS, STEP_S = 30, 0.1
LEFT_HIP, RIGHT_HIP = 11, 12


@dataclass(frozen=True)
class PostureConfig:
    limit: float = 0.6  # the network's score from which it looks like a fall
    hold_s: float = 0.3  # for so long
    cooldown_s: float = 8.0
    handover_s: float = 2.0  # a new track may continue a near one lost this recently
    min_seen: int = 5  # pictures of a person before they are judged
    before_s: float = 1.0  # the fall began about this long before the network was sure


@dataclass(frozen=True)
class _Moment:
    ts: float
    box: np.ndarray
    points: np.ndarray  # (17, 3): x, y, how sure

    @property
    def size(self) -> float:
        return float(max(self.box[2] - self.box[0], self.box[3] - self.box[1], 1.0))


def _array(packed: dict) -> np.ndarray:
    raw = np.frombuffer(base64.b64decode(packed["data"]), dtype="<f4")
    return raw.reshape(packed["shape"]).astype(np.float32)


class PostureNet:
    """The average of several small convolutional networks, without PyTorch."""

    def __init__(self, weights: Path = WEIGHTS) -> None:
        doc = json.loads(weights.read_text(encoding="utf-8"))
        self.name = str(doc["name"])
        self._nets = [{k: _array(v) for k, v in net.items()} for net in doc["networks"]]

    def score(self, window: np.ndarray) -> float:
        """0 to 1 for a window of (STEPS, 51): where the points are, then how sure they are."""
        where, sure = window[:, :34], window[:, 34:]
        hip = (where[:, 2 * LEFT_HIP : 2 * LEFT_HIP + 2] + where[:, 2 * RIGHT_HIP : 2 * RIGHT_HIP + 2]) / 2
        posture = where - np.tile(hip, 17)
        x = np.concatenate([where, posture, sure], 1).astype(np.float32)
        mean = sum(self._one(net, x) for net in self._nets) / len(self._nets)
        return float(1 / (1 + math.exp(-mean)))

    @staticmethod
    def _one(net: dict[str, np.ndarray], x: np.ndarray) -> float:
        for i, stride in enumerate((1, 2, 2)):
            kernel = net[f"conv{i}"]  # (out, in, 5)
            padded = np.pad(x, ((2, 2), (0, 0)))
            pieces = np.lib.stride_tricks.sliding_window_view(padded, 5, axis=0)[::stride]  # (time, in, 5)
            x = pieces.reshape(len(pieces), -1) @ kernel.reshape(len(kernel), -1).T + net[f"bias{i}"]
            x = np.maximum(x, 0)
        return float(np.concatenate([x.max(0), x[-1]]) @ net["head"] + net["head_bias"][0])


def window(moments: Sequence[_Moment]) -> np.ndarray:
    """The last three seconds, wherever and however large somebody is in the picture. Steps in which they were
    not seen are zero."""
    ts = np.array([m.ts for m in moments])
    gap = float(np.median(np.diff(ts))) if len(ts) > 1 else STEP_S
    want = ts[-1] - np.arange(STEPS - 1, -1, -1) * STEP_S
    near = np.abs(ts[None] - want[:, None]).argmin(1)
    seen = np.abs(ts[near] - want) <= 0.6 * max(gap, STEP_S)  # a slower computer has fewer pictures
    out = np.zeros((STEPS, 51), np.float32)
    chosen = [moments[i] for i in near[seen]]
    size = max(m.size for m in chosen)
    origin = chosen[0].points[[LEFT_HIP, RIGHT_HIP], :2].mean(0)
    points = np.stack([m.points for m in chosen])
    out[seen, :34] = ((points[..., :2] - origin) / size).reshape(len(chosen), 34)
    out[seen, 34:] = points[..., 2]
    return out


class PostureRule:
    name = "posture-v1"

    def __init__(self, config: PostureConfig | None = None, net: PostureNet | None = None) -> None:
        self.cfg, self._net = config or PostureConfig(), net or PostureNet()
        self._history: dict[int, deque[_Moment]] = {}
        self._since: dict[int, float] = {}
        self._last_emit: dict[int, float] = {}

    def update(self, frame: Frame, tracks: Sequence[Track]) -> list[EventCandidate]:
        cfg, out = self.cfg, []
        people = [t for t in tracks if t.detection.points is not None]
        live = {t.track_id for t in people}
        for t in people:
            assert t.detection.points is not None
            now = _Moment(frame.ts, np.array(t.detection.box), t.detection.points)
            if t.track_id not in self._history:
                self._continue_lost(t.track_id, now, live)
            seen = self._history.setdefault(t.track_id, deque())
            seen.append(now)
            while frame.ts - seen[0].ts > STEPS * STEP_S:
                seen.popleft()
            if len(seen) < cfg.min_seen:
                continue
            score = self._net.score(window(seen))
            if score < cfg.limit:
                self._since.pop(t.track_id, None)
                continue
            since = self._since.setdefault(t.track_id, frame.ts)
            cooling = frame.ts - self._last_emit.get(t.track_id, -math.inf) < cfg.cooldown_s
            if frame.ts - since >= cfg.hold_s - 1e-6 and not cooling:
                self._last_emit[t.track_id] = frame.ts
                out.append(self._candidate(frame, t.track_id, since, score))
        for tid in [i for i, m in self._history.items() if frame.ts - m[-1].ts > cfg.cooldown_s]:
            del self._history[tid]
            for times in (self._since, self._last_emit):
                times.pop(tid, None)
        return out

    def _continue_lost(self, tid: int, now: _Moment, live: set[int]) -> None:
        """Trackers often lose somebody in the middle of a fall and start a new track on the floor."""
        for old, moments in self._history.items():
            last = moments[-1]
            if old in live or now.ts - last.ts > self.cfg.handover_s:
                continue
            a, b = last.box, now.box
            gap = math.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2)
            if gap <= max(last.size, now.size):
                self._history[tid] = self._history.pop(old)
                for times in (self._since, self._last_emit):
                    if old in times:
                        times[tid] = times.pop(old)
                return

    def _candidate(self, frame: Frame, tid: int, since: float, score: float) -> EventCandidate:
        seen = self._history[tid]
        height, width = frame.image.shape[:2]
        boxes = np.stack([m.box for m in seen])
        before = min(seen, key=lambda m: m.box[1])  # when the head was highest
        now = seen[-1]
        region = (
            max(float(boxes[:, 0].min()) / width, 0.0), max(float(boxes[:, 1].min()) / height, 0.0),
            min(float(boxes[:, 2].max()) / width, 1.0), min(float(boxes[:, 3].max()) / height, 1.0),
        )  # fmt: skip
        w, h = now.box[2] - now.box[0], now.box[3] - now.box[1]
        return EventCandidate(
            camera_id=frame.camera_id,
            kind=EventKind.FALL,
            ts_start=since - self.cfg.before_s,
            ts_detect=frame.ts,
            confidence=score,
            evidence={
                "aspect": round(float(w / max(h, 1)), 2),
                "height_px": round(float(h), 1),
                "upright_height_px": round(float(before.box[3] - before.box[1]), 1),
                # They may still be on their way down, so half a body below the start counts at least.
                "head_y": round(float(max(now.box[1], before.box[1] + 0.5 * before.size)), 1),
                "ended": "posture",
                "rule": self.name,
                "region": region,
            },
            track_ids=(tid,),
        )
