"""Read clips as BGR frames. Real recordings are video files; the synthetic suite uses .npz
because lossless frames keep CI results identical across ffmpeg builds."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np


def iter_frames(path: Path) -> Iterator[tuple[float, np.ndarray]]:
    """Yield (media_time_s, BGR uint8 frame)."""
    if path.suffix == ".npz":
        with np.load(path) as data:
            frames, fps = data["frames"], float(data["fps"])
            for i in range(len(frames)):
                yield i / fps, frames[i]
        return

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise OSError(f"cannot open video {path}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        if fps <= 0:
            raise OSError(f"{path} reports no frame rate")
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield i / fps, frame
            i += 1
    finally:
        cap.release()
