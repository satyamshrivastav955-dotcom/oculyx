"""Frame sources. A source yields `Frame`s with a monotonic media clock."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import cv2

from oculyx.core.types import Frame


def video_frames(
    path: Path, camera_id: str, *, target_fps: float | None = None, max_side: int | None = None
) -> Iterator[Frame]:
    """Decode a file. `target_fps` drops frames to analyse at a lower rate (media time is preserved);
    `max_side` downscales so the longest edge is at most that many pixels."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise OSError(f"cannot open video {path}")
    try:
        native = cap.get(cv2.CAP_PROP_FPS) or 0.0
        if native <= 0:
            raise OSError(f"{path} reports no frame rate")
        step = max(1, round(native / target_fps)) if target_fps else 1
        i = 0
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % step == 0:
                ok, image = cap.retrieve()
                if not ok:
                    break
                if max_side:
                    h, w = image.shape[:2]
                    scale = max_side / max(h, w)
                    if scale < 1:
                        image = cv2.resize(
                            image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
                        )
                yield Frame(camera_id=camera_id, index=i, ts=i / native, image=image)
            i += 1
    finally:
        cap.release()
