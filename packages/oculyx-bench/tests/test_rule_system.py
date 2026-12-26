from pathlib import Path

import numpy as np
import pytest

from oculyx.bench.rule_system import AnalysisSettings, DetectionCache, Seen, _load, _save, ahead, one_per_fall
from oculyx.core.types import Detection, EventCandidate, EventKind


class CountingDetector:
    name = "counting"

    def __init__(self):
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        return [Detection("person", 0.9, (1.0, 2.0, 3.0, 4.0))] if frame.index % 2 == 0 else []

    def close(self):
        pass


def test_save_load_round_trip(tmp_path):
    rows = [
        (0.0, [Detection("person", 0.5, (0, 0, 10, 20)), Detection("person", 0.7, (5, 5, 9, 9))]),
        (0.1, []),
        (0.2, [Detection("person", 0.9, (1, 2, 3, 4))]),
    ]
    path = tmp_path / "c.npz"
    _save(path, Seen(rows, (48, 64)))
    seen = _load(path)
    back = seen.rows
    assert seen.shape == (48, 64) and seen.blank.shape == (48, 64, 3)
    assert [t for t, _ in back] == [0.0, 0.1, 0.2]
    assert [len(d) for _, d in back] == [2, 0, 1]
    assert back[0][1][1].box == (5.0, 5.0, 9.0, 9.0)
    assert abs(back[2][1][0].score - 0.9) < 1e-6


def test_the_points_of_the_body_are_saved_with_everybody(tmp_path):
    body = np.random.default_rng(0).random((17, 3), np.float32)
    here = Detection("person", 0.5, (0, 0, 10, 20), body), Detection("person", 0.7, (5, 5, 9, 9), body + 1)
    _save(tmp_path / "c.npz", Seen([(0.0, []), (0.1, list(here))], (48, 64)))
    first, second = _load(tmp_path / "c.npz").rows[1][1]
    assert (first.points == body).all() and (second.points == body + 1).all()


def _tiny_video(path: Path, frames=12, fps=10):
    import cv2

    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (32, 24))
    for i in range(frames):
        writer.write(np.full((24, 32, 3), i * 5, dtype=np.uint8))
    writer.release()


def test_cache_computes_once_then_reuses(tmp_path):
    clip = tmp_path / "clip.avi"
    _tiny_video(clip)
    det = CountingDetector()
    cache = DetectionCache(tmp_path / "cache")
    settings = AnalysisSettings(target_fps=10, max_side=32)
    first = cache.get_or_compute(clip, "counting", settings, lambda: det)
    calls = det.calls
    assert calls == len(first.rows) > 0 and first.shape == (24, 32)
    second = cache.get_or_compute(clip, "counting", settings, lambda: det)
    assert det.calls == calls  # served from cache
    assert second.shape == first.shape
    assert [len(d) for _, d in second.rows] == [len(d) for _, d in first.rows]


def test_many_clips_at_once_give_the_same_as_one_by_one(tmp_path):
    clips = [tmp_path / f"{i}.avi" for i in range(5)]
    for i, clip in enumerate(clips):
        _tiny_video(clip, frames=4 + 3 * i)

    class Brightness(CountingDetector):
        def detect(self, frame):
            return [Detection("person", float(frame.image.mean()) / 255, (0.0, 0.0, 1.0, 1.0))]

    together, single = DetectionCache(tmp_path / "a"), DetectionCache(tmp_path / "b")
    how = "brightness", AnalysisSettings(target_fps=10, max_side=32), Brightness
    together.compute(clips, *how)
    assert [together.get_or_compute(c, *how) for c in clips] == [
        single.get_or_compute(c, *how) for c in clips
    ]
    dark = DetectionCache(tmp_path / "c")
    dark.compute(clips, *how, lambda image: image // 2)
    light, dim = (sum(d.score for _, ds in cache.get_or_compute(clips[4], *how).rows for d in ds)
                  for cache in (together, dark))  # fmt: skip
    assert 0 < dim < 0.6 * light


def test_only_a_few_results_are_prepared_ahead():
    started = []

    def work(i):
        started.append(i)
        if i == 7:
            raise ValueError("seven")
        return i * i

    results = ahead(work, range(10), threads=2)
    assert next(results) == 0
    assert max(started) <= 3
    assert [next(results) for _ in range(6)] == [1, 4, 9, 16, 25, 36]
    with pytest.raises(ValueError, match="seven"):
        next(results)


def test_half_a_video_is_never_saved(tmp_path):
    clip = tmp_path / "clip.avi"
    _tiny_video(clip, frames=40)
    clip.write_bytes(clip.read_bytes()[: clip.stat().st_size // 2])
    with pytest.raises(OSError, match="ends after"):
        DetectionCache(tmp_path / "cache").get_or_compute(clip, "x", AnalysisSettings(), CountingDetector)
    assert not list(tmp_path.rglob("*.npz"))


def test_cache_key_changes_with_settings(tmp_path):
    clip = tmp_path / "clip.avi"
    _tiny_video(clip)
    det = CountingDetector()
    cache = DetectionCache(tmp_path / "cache")
    cache.get_or_compute(clip, "counting", AnalysisSettings(10, 32), lambda: det)
    calls = det.calls
    cache.get_or_compute(clip, "counting", AnalysisSettings(5, 32), lambda: det)
    assert det.calls > calls


def test_a_fall_that_both_rules_report_is_one_alert():
    def says(rule, ts):
        return EventCandidate("cam", EventKind.FALL, ts - 1, ts, 0.9, {"rule": rule})

    first, other, again, later = says("a", 2.0), says("b", 3.0), says("a", 10.0), says("b", 20.0)
    assert one_per_fall([first, other, again, later]) == [first, again, later]
