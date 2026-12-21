"""What the vision model gets to see: which frames, and at what resolution.

  full      the whole picture, scaled so its longest side is `side`
  crop      only the region around the person, scaled to `fovea_side`
  foveated  two clips of the same moments: a small one of the whole room and a sharp one of the person

The number of visual tokens, and so the time and memory of a check, depends only on frame count and
resolution. Cropping and foveation spend that budget where the person is. Measured on the same moments
(BENCHMARKS.md), more frames of the whole picture did better, so that is what the product uses; the other
two views stay for the comparison.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np

from oculyx.core.types import Frame

Region = tuple[float, float, float, float]  # x1, y1, x2, y2 as fractions of the picture
WHOLE: Region = (0.0, 0.0, 1.0, 1.0)


@dataclass(frozen=True)
class ViewConfig:
    mode: Literal["full", "crop", "foveated"] = "full"
    frames: int = 16
    side: int = 640
    context_side: int = 320
    fovea_side: int = 448

    @property
    def key(self) -> str:
        """Identifies the view in cache keys and result records."""
        sizes = {
            "full": f"s{self.side}",
            "crop": f"z{self.fovea_side}",
            "foveated": f"c{self.context_side}z{self.fovea_side}",
        }
        return f"f{self.frames}-{sizes[self.mode]}"


def sample_evenly(frames: Sequence[Frame], n: int) -> list[Frame]:
    if len(frames) <= n:
        return list(frames)
    idx = np.linspace(0, len(frames) - 1, n).round().astype(int)
    return [frames[i] for i in idx]


def expand(region: Region, margin: float = 0.25, smallest: float = 0.2) -> Region:
    """Grow a region by `margin` of its size on every side, to at least `smallest` of the picture, and
    keep it inside. The floor and furniture around a person are part of the evidence."""

    def grow(lo: float, hi: float) -> tuple[float, float]:
        size = min(1.0, max((hi - lo) * (1 + 2 * margin), smallest))
        lo = min(max((lo + hi - size) / 2, 0.0), 1.0 - size)
        return lo, lo + size

    x1, x2 = grow(region[0], region[2])
    y1, y2 = grow(region[1], region[3])
    return x1, y1, x2, y2


def _scaled(image: np.ndarray, side: int) -> np.ndarray:
    h, w = image.shape[:2]
    scale = side / max(h, w)
    if scale < 1:  # enlarging adds tokens but no information
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def _cut(image: np.ndarray, region: Region) -> np.ndarray:
    h, w = image.shape[:2]
    x1, y1 = int(region[0] * w), int(region[1] * h)
    x2, y2 = max(x1 + 1, round(region[2] * w)), max(y1 + 1, round(region[3] * h))
    return image[y1:y2, x1:x2]


def build(clip: Sequence[Frame], region: Region | None, config: ViewConfig) -> list[np.ndarray]:
    """The RGB clips to show, each (frames, height, width, 3). Without a region the whole picture is used."""
    frames = sample_evenly(clip, config.frames)
    if len(frames) % 2:  # Qwen3-VL merges frames in pairs; repeat the last to keep the clip whole
        frames.append(frames[-1])
    close = expand(region) if region else WHOLE

    def stack(side: int, area: Region) -> np.ndarray:
        return np.stack([_scaled(_cut(f.image, area), side) for f in frames])

    if config.mode == "full":
        return [stack(config.side, WHOLE)]
    if config.mode == "crop":
        return [stack(config.fovea_side, close)]
    return [stack(config.context_side, WHOLE), stack(config.fovea_side, close)]
