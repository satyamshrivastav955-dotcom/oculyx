"""Protocols for every swappable stage. Implementations live in their own packages."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from oculyx.core.types import (
    Alert,
    Assessment,
    DeliveryResult,
    Detection,
    Event,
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

    def close(self) -> None: ...


@runtime_checkable
class EventStore(Protocol):
    def add(self, event: Event) -> None: ...

    def get(self, event_id: str) -> Event | None: ...

    def search(self, query: str, limit: int = 20) -> list[Event]: ...

    def recent(self, limit: int = 50) -> list[Event]: ...


@runtime_checkable
class AlertTransport(Protocol):
    """One delivery channel. `test()` must work without a real event, for the settings screen."""

    name: str
    max_text_chars: int
    carries_images: bool

    def send(self, alert: Alert) -> DeliveryResult: ...

    def test(self) -> DeliveryResult: ...
