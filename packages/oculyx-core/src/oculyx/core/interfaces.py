"""Protocols for every swappable stage. Implementations live in their own packages."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from oculyx.core.types import (
    Assessment,
    Detection,
    EventCandidate,
    Frame,
    Track,
)


@runtime_checkable
class Detector(Protocol):
    name: str

    def detect(self, frame: Frame) -> list[Detection]: ...

    def close(self) -> None: ...


@runtime_checkable
class Tracker(Protocol):
    def update(self, detections: Sequence[Detection], ts: float) -> list[Track]: ...


@runtime_checkable
class EventRule(Protocol):
    """Turns per-frame perception into event candidates. Stateful per camera."""

    name: str

    def update(self, frame: Frame, tracks: Sequence[Track]) -> list[EventCandidate]: ...


@runtime_checkable
class Reasoner(Protocol):
    """Looks at a short clip around a candidate. Must never be called on every frame."""

    name: str

    def assess(self, candidate: EventCandidate, clip: Sequence[Frame]) -> Assessment: ...

    def describe(self, clip: Sequence[Frame]) -> str:
        """What happened in the clip that was just assessed, in a sentence, or nothing."""
        ...

    def matches(self, question: str, texts: Sequence[str]) -> list[float]:
        """For each saved description, the probability that it is what `question` looks for. May be called
        while a clip is assessed on another thread, and must not make that wait long."""
        ...

    def close(self) -> None: ...
