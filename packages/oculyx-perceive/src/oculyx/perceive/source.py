"""Frame sources. A source yields `Frame`s with a monotonic media clock."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Generator, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import cv2
import numpy as np

from oculyx.core.types import Frame

STREAMS = ("rtsp", "rtsps", "http", "https")
REPLAY = "replay:"
STREAM_TIMEOUT_MS = 8000


def _shrink(image: np.ndarray, max_side: int) -> np.ndarray:
    h, w = image.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return image
    return cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


class Truncated(OSError):
    """A video ended well before the end that it announces: the file is damaged, or reading it took too
    long. Without this it would look exactly like a shorter video."""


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
        announced = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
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
                    image = _shrink(image, max_side)
                yield Frame(camera_id=camera_id, index=i, ts=i / native, image=image)
            i += 1
        if announced - i > native / 2:  # the announced number is an estimate
            raise Truncated(f"{path} ends after {i / native:.1f} of {announced / native:.1f} seconds")
    finally:
        cap.release()


class SourceError(RuntimeError):
    """The source could not be opened, or was lost and did not come back."""


def redact(spec: str) -> str:
    """Camera URLs often embed a password. Only the redacted form may be stored, printed or logged."""
    scheme, separator, rest = spec.partition("://")
    if not separator:
        return spec
    # A password may contain anything, also "@", "/" and "?", so all before the last "@" goes. Query
    # strings can carry tokens too.
    return f"{scheme}://{re.split(r'[?#]', rest.rpartition('@')[2])[0]}"


class FileSource:
    """A recorded video. `ended` says whether the whole file was decoded."""

    live = False

    def __init__(self, path: Path, *, target_fps: float = 10.0, max_side: int = 640) -> None:
        if not path.is_file():
            raise SourceError(f"no such video: {path}")
        self.path, self.name = path, path.name
        self.target_fps, self.max_side = target_fps, max_side
        self.reconnects = 0
        self.ended = "not started"

    def frames(self) -> Generator[Frame]:
        self.ended, ended, empty = "stopped early", "complete", True
        try:
            for frame in video_frames(
                self.path, self.path.stem, target_fps=self.target_fps, max_side=self.max_side
            ):
                empty = False
                yield frame
        except Truncated:
            ended = "truncated"
        except OSError as exc:
            raise SourceError(str(exc)) from exc
        if empty:
            raise SourceError(f"no readable frames in {self.path.name}")
        self.ended = ended


class ReplaySource(FileSource):
    """A recorded video played at its real speed, as if it were a camera: for demonstrations and long
    tests. Like a camera, it does not wait for slow analysis; late frames are skipped. Its time begins
    with the first picture, not while the file is still being opened."""

    live = True

    def __init__(
        self,
        path: Path,
        *,
        target_fps: float = 10.0,
        max_side: int = 640,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        super().__init__(path, target_fps=target_fps, max_side=max_side)
        self.name = f"replay of {path.name}"
        self._clock, self.sleep = clock, sleep

    def frames(self) -> Generator[Frame]:
        start: float | None = None
        for frame in super().frames():
            if start is None:
                start = self._clock() - frame.ts
            early = start + frame.ts - self._clock()
            if early > 0:
                self.sleep(early)
            if early > -1.0 / self.target_fps:
                yield frame


def open_capture(spec: int | str) -> cv2.VideoCapture:
    if isinstance(spec, int):
        return cv2.VideoCapture(spec)
    # Without these limits a dead network camera blocks reading, and stopping, for 30 seconds.
    limits = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, STREAM_TIMEOUT_MS]
    limits += [cv2.CAP_PROP_READ_TIMEOUT_MSEC, STREAM_TIMEOUT_MS]
    return cv2.VideoCapture(spec, cv2.CAP_FFMPEG, limits)


class CameraSource:
    """A webcam index or stream URL. Timestamps come from a monotonic clock, so a dropped connection
    shows up as a gap in time instead of silently compressing it. Frames between analysed ones are
    grabbed and discarded, which keeps the driver's buffer from serving stale pictures."""

    live = True

    def __init__(
        self,
        spec: int | str,
        *,
        target_fps: float = 10.0,
        max_side: int = 640,
        max_retries: int = 5,
        open_capture: Callable[[int | str], Any] = open_capture,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Any] = time.sleep,
    ) -> None:
        self._spec = spec
        self.name = f"camera {spec}" if isinstance(spec, int) else redact(spec)
        self.target_fps, self.max_side, self.max_retries = target_fps, max_side, max_retries
        self._open, self._clock = open_capture, clock
        self.sleep = sleep  # replaceable, so a caller can cut a reconnect wait short
        self.reconnects = 0
        self.ended = "not started"

    def _connect(self, retries: int) -> Any:
        """Open the camera and prove it by grabbing a frame; an opened handle alone proves nothing."""
        for attempt in range(retries + 1):
            cap = self._open(self._spec)
            if cap.isOpened() and cap.grab():
                return cap
            cap.release()
            if attempt < retries:
                self.sleep(min(2.0**attempt, 30.0))
        self.ended = "lost"
        raise SourceError(f"{self.name} did not respond")

    def frames(self) -> Generator[Frame]:
        cap = self._connect(retries=0)  # a wrong address should be reported at once
        self.ended = "stopped"
        start, due, index = self._clock(), 0.0, 0
        try:
            while True:
                if not cap.grab():
                    cap.release()
                    self.reconnects += 1
                    cap = self._connect(self.max_retries)
                    continue
                ts = self._clock() - start
                if ts < due:
                    continue
                ok, image = cap.retrieve()
                if not ok:
                    continue
                due = ts + 1.0 / self.target_fps
                yield Frame(self.name, index, ts, _shrink(image, self.max_side))
                index += 1
        finally:
            cap.release()


def open_source(spec: str, **options: Any) -> FileSource | CameraSource:
    """`0` is a webcam, `rtsp://...` a network camera, `replay:<video>` a video played as if it were a
    camera, and anything else a video file."""
    if spec.isdigit():
        return CameraSource(int(spec), **options)
    if spec.startswith(REPLAY):
        return ReplaySource(Path(spec.removeprefix(REPLAY)), **options)
    if "://" in spec:
        # The video library also understands addresses that read local files or run filters.
        if urlsplit(spec).scheme.lower() not in STREAMS:
            raise SourceError(f"a camera address must start with one of: {', '.join(STREAMS)}")
        return CameraSource(spec, **options)
    return FileSource(Path(spec), **options)
