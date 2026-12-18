import cv2
import numpy as np
import pytest

from oculyx.perceive.source import CameraSource, FileSource, SourceError, open_source, redact

IMG = np.zeros((48, 64, 3), dtype=np.uint8)


class FakeCapture:
    """`script` is shared between connections: True = a frame, False = a failed read."""

    def __init__(self, script, clock, opened=True):
        self.script, self.clock, self.opened = script, clock, opened

    def isOpened(self):  # noqa: N802 - OpenCV's name
        return self.opened

    def grab(self):
        self.clock[0] += 0.05
        return self.script.pop(0) if self.script else False

    def retrieve(self):
        return True, IMG

    def release(self):
        pass


def camera(script, **kw):
    clock = [0.0]
    waits = []

    def sleep(s):
        waits.append(s)
        clock[0] += s

    src = CameraSource(
        0,
        open_capture=lambda spec: FakeCapture(script, clock, **kw),
        clock=lambda: clock[0],
        sleep=sleep,
        max_retries=2,
    )
    return src, waits


def test_camera_samples_at_the_target_rate():
    src, _ = camera([True] * 41)
    got = []
    with pytest.raises(SourceError):
        for f in src.frames():
            got.append(f.ts)
    assert 18 <= len(got) <= 21  # 2 s of 20 fps input analysed at 10 fps
    assert got == sorted(got)


def test_camera_reconnects_and_the_gap_stays_in_the_timestamps():
    src, waits = camera([True] * 5 + [False, False] + [True] * 5)
    ts = []
    with pytest.raises(SourceError):
        for f in src.frames():
            ts.append(f.ts)
    assert src.reconnects >= 1 and waits[0] == 1.0
    assert max(b - a for a, b in zip(ts, ts[1:], strict=False)) >= 1.0
    assert src.ended == "lost"


def test_camera_that_never_opens_is_an_error():
    src, waits = camera([], opened=False)
    with pytest.raises(SourceError, match="3 attempts"):
        next(src.frames())
    assert waits == [1.0, 2.0]


def test_camera_password_is_never_kept_in_the_name():
    url = "rtsp://admin:secret@10.0.0.5:554/live?token=abc"
    assert redact(url) == "rtsp://10.0.0.5:554/live"
    assert "secret" not in open_source(url).name
    assert redact("clips/a.mp4") == "clips/a.mp4"


def write_clip(path, n=30):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 48))
    for _ in range(n):
        out.write(IMG)
    out.release()


def test_file_source_reports_completion(tmp_path):
    write_clip(tmp_path / "a.mp4")
    src = open_source(str(tmp_path / "a.mp4"))
    assert isinstance(src, FileSource)
    assert len(list(src.frames())) == 10 and src.ended == "complete"


def test_missing_and_unreadable_files_are_errors(tmp_path):
    with pytest.raises(SourceError):
        open_source(str(tmp_path / "none.mp4"))
    (tmp_path / "bad.mp4").write_bytes(b"not a video")
    with pytest.raises(SourceError):
        list(open_source(str(tmp_path / "bad.mp4")).frames())
