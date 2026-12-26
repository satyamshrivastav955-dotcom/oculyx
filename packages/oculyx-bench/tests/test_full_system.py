import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from oculyx.bench.full_system import FullSystem
from oculyx.core.config import VisionConfig
from oculyx.core.types import Assessment, EventCandidate, EventKind

CANDIDATE = EventCandidate("cam", EventKind.FALL, 2.0, 3.0, 0.9, {"region": (0.1, 0.1, 0.5, 0.9)})


class Rule:
    name = "rule"
    settings = SimpleNamespace(target_fps=10.0, max_side=320)
    detector_key = "detector"

    def candidates(self, clip):
        return [CANDIDATE]


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "a.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 30, (640, 480))
    for i in range(180):
        out.write(np.full((480, 640, 3), i, np.uint8))
    out.release()
    return SimpleNamespace(path=path, camera_id="cam", clip_id="a")


def system(tmp_path, probability, seen, **limits):
    class Reasoner:
        def assess(self, candidate, frames):
            seen.append(frames)
            return Assessment(probability, latency_s=0.5, visual_tokens=100)

    return FullSystem(Rule(), Reasoner, "fake", VisionConfig(**limits), tmp_path / "cache")


@pytest.mark.parametrize(
    ("probability", "verdict", "alerts"),
    [(0.9, "confirmed", 1), (0.5, "unconfirmed", 1), (None, "unconfirmed", 1), (0.1, "rejected", 0)],
)
def test_only_a_rejection_silences_a_fall(tmp_path, clip, probability, verdict, alerts):
    s = system(tmp_path, probability, [])
    found = s.process_clip(clip)
    assert len(found) == alerts and s.stats()[verdict] == 1
    if found:
        assert found[0].alert_time_s == 3.5  # an alert cannot leave before the model has answered


def test_the_model_sees_what_it_would_see_live_and_is_asked_once(tmp_path, clip):
    seen = []
    system(tmp_path, 0.5, seen).process_clip(clip)
    (frames,) = seen
    assert 0.5 <= frames[0].ts <= 0.6 and 3.4 <= frames[-1].ts <= 3.5 and len(frames) == 31
    assert frames[0].image.shape == (240, 320, 3)
    # Other limits judge the saved answer again without asking the model.
    strict = system(tmp_path, 0.5, seen, reject_below=0.6, confirm_from=0.6)
    assert strict.process_clip(clip) == [] and len(seen) == 1
    (saved,) = (tmp_path / "cache").rglob("*.json")
    assert json.loads(saved.read_text())["visual_tokens"] == 100


@pytest.mark.parametrize(
    ("answers", "asked", "alerts"),
    [([0.9, 0.9, 0.9], 2, [2.5, 12.5]), ([0.1, 0.9, 0.1], 3, [3.5]), ([0.1, 0.1, 0.1], 3, [])],
)
def test_two_rules_that_see_one_fall_raise_one_alarm(tmp_path, clip, answers, asked, alerts):
    left = iter(answers)

    class Both(Rule):
        def candidates(self, clip):
            return [
                EventCandidate("cam", EventKind.FALL, t - 1, t, 0.9, {"rule": rule, "region": (0, 0, 1, 1)})
                for t, rule in ((2.0, "outline"), (3.0, "posture"), (12.0, "outline"))
            ]

    class Reasoner:
        def assess(self, candidate, frames):
            return Assessment(next(left), latency_s=0.5, visual_tokens=100)

    s = FullSystem(Both(), Reasoner, "fake", VisionConfig(), tmp_path / "cache")
    assert [p.alert_time_s for p in s.process_clip(clip)] == alerts
    assert s.stats()["candidates"] == asked
