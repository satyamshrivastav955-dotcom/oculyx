"""Notices a picture in which nobody could be seen: too dark, or covered.

A monitor that sees nothing looks exactly like a quiet room, so this has to be reported.
"""

from __future__ import annotations

import cv2
import numpy as np

DARK = 20.0  # mean brightness of 255; in darker pictures one fall in six or more is missed (BENCHMARKS.md)
FLAT = 6.0  # brightness spread below which there is no scene, only a covered lens


def light(image: np.ndarray) -> tuple[float, float]:
    """Mean brightness and its spread, on a small grey copy."""
    small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (64, 48), interpolation=cv2.INTER_AREA)
    mean, spread = cv2.meanStdDev(small)
    return float(mean[0, 0]), float(spread[0, 0])


def view_problem(image: np.ndarray) -> str | None:
    mean, spread = light(image)
    if mean < DARK:
        return "The picture is too dark to see people."
    if spread < FLAT:
        return "The camera seems to be covered."
    return None
