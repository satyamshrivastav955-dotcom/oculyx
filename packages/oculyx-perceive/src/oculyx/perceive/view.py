"""Notices a view in which nobody could be seen: too dark, or covered.

A monitor that sees nothing looks exactly like a quiet room, so this has to be reported. Judged once a
second on a small grey copy. A problem counts only after `hold_s`, so a light that flickers or someone
passing close to the lens is not reported.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2

from oculyx.core.types import Frame


@dataclass(frozen=True)
class ViewLimits:
    dark: float = 12.0  # mean brightness of 255 below which people are not found (BENCHMARKS.md)
    flat: float = 6.0  # brightness spread below which there is no scene, only a covered lens
    every_s: float = 1.0
    hold_s: float = 10.0


class ViewCheck:
    def __init__(self, limits: ViewLimits | None = None) -> None:
        self.limits = limits or ViewLimits()
        self.problem: str | None = None
        self._next = 0.0
        self._seen: str | None = None
        self._since = 0.0

    def update(self, frame: Frame) -> str | None:
        """The current problem in plain words, or None."""
        if frame.ts < self._next:
            return self.problem
        self._next = frame.ts + self.limits.every_s
        found = self._look(frame)
        if found != self._seen:
            self._seen, self._since = found, frame.ts
        if frame.ts - self._since >= self.limits.hold_s or found is None:
            self.problem = found
        return self.problem

    def _look(self, frame: Frame) -> str | None:
        small = cv2.resize(
            cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY), (64, 48), interpolation=cv2.INTER_AREA
        )
        mean, spread = (float(v[0, 0]) for v in cv2.meanStdDev(small))
        if mean < self.limits.dark:
            return "The picture is too dark to see people."
        if spread < self.limits.flat:
            return "The camera seems to be covered."
        return None
