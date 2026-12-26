"""Data that flows between pipeline stages.

These types are the contract between packages. Perception, reasoning, events and memory depend on
this module and on the Protocols in `oculyx.core.interfaces`, never on each other, so any stage can be
swapped (a different detector, a different VLM runtime) without touching the rest. Keep them small,
immutable and free of heavy imports.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np

Box = tuple[float, float, float, float]  # x1, y1, x2, y2


def as_box(values: Iterable[Any]) -> Box:
    x1, y1, x2, y2 = (float(v) for v in values)
    return x1, y1, x2, y2


class EventKind(enum.StrEnum):
    FALL = "fall"


class Severity(enum.IntEnum):
    INFO = 0
    NOTICE = 1
    WARNING = 2
    CRITICAL = 3


@dataclass(frozen=True)
class Frame:
    """One decoded frame. `ts` is the media/capture clock in seconds, monotonic per camera."""

    camera_id: str
    index: int
    ts: float
    image: np.ndarray  # BGR uint8, HxWx3


@dataclass(frozen=True)
class Detection:
    label: str
    score: float
    box: Box  # in pixels
    # 17 points of the body in COCO's order, each x, y in pixels and how sure it is; None if not looked for
    points: np.ndarray | None = field(default=None, compare=False, repr=False)

    @property
    def width(self) -> float:
        return self.box[2] - self.box[0]

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]

    @property
    def center(self) -> tuple[float, float]:
        return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)


@dataclass(frozen=True)
class Track:
    track_id: int
    detection: Detection
    age: int  # frames since the track was created
    ts: float


@dataclass(frozen=True)
class EventCandidate:
    """Raised by cheap perception rules. Not yet an alert: reasoning may confirm or reject it."""

    camera_id: str
    kind: EventKind
    ts_start: float  # when the event began, best estimate on the media clock
    ts_detect: float  # when perception noticed it
    confidence: float  # perception's own confidence, 0..1
    evidence: Mapping[str, Any] = field(default_factory=dict)
    track_ids: tuple[int, ...] = ()

    @property
    def clip_span(self) -> tuple[float, float]:
        """The part of the video that belongs to it: what the vision model sees, and what is saved."""
        return self.ts_start - 1.5, self.ts_detect + 0.5


@dataclass(frozen=True)
class Assessment:
    """The reasoner's opinion on a candidate. `probability` is its own estimate that the event was real,
    or None when it gave no usable answer. What to do with it is decided elsewhere."""

    probability: float | None
    model: str = ""
    latency_s: float = 0.0
    visual_tokens: int = 0
    note: str = ""
