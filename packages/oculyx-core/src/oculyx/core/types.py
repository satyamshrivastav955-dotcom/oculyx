"""Data that flows between pipeline stages.

These types are the contract between packages. Perception, reasoning, memory and alerts depend on
this module and on the Protocols in `oculyx.core.interfaces`, never on each other, so any stage can be
swapped (a different detector, a different VLM runtime, a different transport) without touching the
rest. Keep them small, immutable and free of heavy imports.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np


class EventKind(enum.StrEnum):
    FALL = "fall"
    FIRE = "fire"
    SMOKE = "smoke"
    INTRUSION = "intrusion"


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
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels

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


@dataclass(frozen=True)
class Assessment:
    """The reasoner's verdict on a candidate. `confirmed` is None when no reasoner could run."""

    confirmed: bool | None
    description: str
    severity: Severity
    confidence: float
    latency_s: float = 0.0
    model: str = ""
    visual_tokens: int = 0
    notes: str = ""


@dataclass(frozen=True)
class Event:
    """What is stored and alerted on: a candidate plus the reasoner's assessment."""

    event_id: str
    candidate: EventCandidate
    assessment: Assessment
    keyframe_path: str | None = None
    clip_path: str | None = None


@dataclass(frozen=True)
class Alert:
    """A short message for a person. Transports decide how much of it they can carry."""

    event_id: str
    camera_id: str
    kind: EventKind
    severity: Severity
    text: str  # one sentence, no names
    ts: float
    confirmed: bool | None = None
    image_jpeg: bytes | None = None


@dataclass(frozen=True)
class DeliveryResult:
    transport: str
    ok: bool
    detail: str = ""
    latency_s: float = 0.0
