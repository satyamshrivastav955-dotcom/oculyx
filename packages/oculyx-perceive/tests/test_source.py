import cv2
import numpy as np
import pytest

from oculyx.perceive import source as source_module
from oculyx.perceive.source import (
    CameraSource,
    FileSource,
    ReplaySource,
    SourceError,
    Truncated,
    open_source,
    redact,
    video_frames,
)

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


def test_a_camera_that_never_opens_is_reported_at_once():
    src, waits = camera([], opened=False)
    with pytest.raises(SourceError, match="camera 0 did not respond"):
        next(src.frames())
    assert waits == [] and src.ended == "lost"


def test_a_lost_camera_is_tried_again_with_growing_pauses():
    src, waits = camera([True])
    with pytest.raises(SourceError):
        list(src.frames())
    assert waits == [1.0, 2.0]


@pytest.mark.parametrize("password", ["secret", "se@cret", "se/cret", "se?cret", "se#cret", "se:cr'et"])
def test_camera_password_is_never_kept_in_the_name(password):
    url = f"rtsp://admin:{password}@10.0.0.5:554/live?token=abc"
    assert redact(url) == open_source(url).name == "rtsp://10.0.0.5:554/live"


def test_an_address_without_a_password_and_a_file_keep_their_name():
    assert redact("rtsp://10.0.0.5/live") == "rtsp://10.0.0.5/live"
    assert redact("clips/a.mp4") == "clips/a.mp4"


def write_clip(path, n=30, codec="mp4v"):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), 30, (64, 48))
    for _ in range(n):
        out.write(IMG)
    out.release()


def test_file_source_reports_completion(tmp_path):
    write_clip(tmp_path / "a.mp4")
    src = open_source(str(tmp_path / "a.mp4"))
    assert isinstance(src, FileSource)
    assert len(list(src.frames())) == 10 and src.ended == "complete"


def test_a_video_that_stops_halfway_is_not_taken_for_a_short_one(tmp_path):
    path = tmp_path / "a.avi"
    write_clip(path, n=90, codec="MJPG")
    assert len(list(video_frames(path, "x"))) == 90
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    src = open_source(str(path))
    assert 10 <= len(list(src.frames())) <= 20 and src.ended == "truncated"
    # A measurement must not go on with half a video.
    with pytest.raises(Truncated, match=r"ends after 1\.\d of 3\.0 seconds"):
        list(video_frames(path, "x"))


def test_missing_and_unreadable_files_are_errors(tmp_path):
    with pytest.raises(SourceError):
        open_source(str(tmp_path / "none.mp4"))
    (tmp_path / "bad.mp4").write_bytes(b"not a video")
    with pytest.raises(SourceError):
        list(open_source(str(tmp_path / "bad.mp4")).frames())


def test_a_replay_keeps_real_time_and_skips_frames_when_analysis_is_slow(tmp_path):
    write_clip(tmp_path / "a.mp4", n=60)
    now = [0.0]

    def sleep(s):
        now[0] += s

    src = ReplaySource(tmp_path / "a.mp4", clock=lambda: now[0], sleep=sleep)
    assert len(list(src.frames())) == 20 and 1.8 <= now[0] <= 2.0
    now[0], seen = 0.0, 0
    for _ in src.frames():
        seen += 1
        now[0] += 0.25  # each frame takes two and a half times as long as it lasts
    assert 7 <= seen <= 10 and src.live and src.name == "replay of a.mp4"


def test_a_replay_loses_nothing_while_its_file_is_opened_slowly(tmp_path, monkeypatch):
    write_clip(tmp_path / "a.mp4", n=9)
    now = [0.0]

    def slow(*args, **kw):
        now[0] += 5.0  # a busy computer
        yield from video_frames(*args, **kw)

    monkeypatch.setattr(source_module, "video_frames", slow)
    src = ReplaySource(tmp_path / "a.mp4", clock=lambda: now[0], sleep=lambda s: None)
    assert len(list(src.frames())) == 3


@pytest.mark.parametrize("spec", ["file:///C:/secret.mp4", "concat://a|b", "lavfi://testsrc"])
def test_only_camera_addresses_are_opened(spec):
    with pytest.raises(SourceError, match="must start with"):
        open_source(spec)
