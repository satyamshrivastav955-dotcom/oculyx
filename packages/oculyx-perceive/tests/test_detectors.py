"""The detector's own logic, with stand-ins for the AI packages, which are not installed for the tests."""

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from oculyx.core.types import Detection, Frame
from oculyx.perceive.detectors import RFDetrDetector, without_twins


@pytest.fixture
def ai(monkeypatch, tmp_path):
    """Stand-ins that note what they are asked to do."""
    seen = SimpleNamespace(threads=[], images=[], options=None, damaged=False, gpu=True, dtype=None)

    class Model:
        def __init__(self, **options):
            seen.options = options

        def inference(self, compile, dtype):  # noqa: A002 - its real name
            seen.dtype = dtype

        def predict(self, image, threshold):
            seen.images.append((image, threshold))
            boxes = np.array([[1, 2, 30, 40], [5, 5, 9, 9]], dtype=np.float32)
            return SimpleNamespace(xyxy=boxes, confidence=np.array([0.9, 0.8]), class_id=np.array([1, 18]))

    class PoseModel(Model):
        people = 2

        def predict(self, image, threshold):
            n = self.people
            boxes = np.array([[1, 2, 30, 40], [5, 5, 9, 9]], dtype=np.float32)[:n]
            return SimpleNamespace(
                xy=np.full((n, 17, 2), 7, np.float32),
                keypoint_confidence=np.full((n, 17), 0.5, np.float32),
                detection_confidence=np.array([0.9, 0.8])[:n],
                data={"xyxy": boxes},
            )

    def validate(path, strict):
        if seen.damaged:
            raise ValueError("truncated")

    cuda = SimpleNamespace(is_available=lambda: seen.gpu)
    modules = {
        "torch": SimpleNamespace(
            cuda=cuda, set_num_threads=seen.threads.append, float16="half", float32="full"
        ),
        "rfdetr": SimpleNamespace(RFDETRNano=Model, RFDETRKeypointPreview=PoseModel),
        "rfdetr.assets": SimpleNamespace(),
        "rfdetr.assets.model_weights": SimpleNamespace(validate_pretrain_weights=validate),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    for size in ("nano", "pose"):
        (tmp_path / RFDetrDetector.file(size)).touch()
    seen.folder, seen.pose_model = tmp_path, PoseModel
    return seen


def test_only_people_are_reported_and_colours_are_in_the_right_order(ai):
    detector = RFDetrDetector(threshold=0.2, weights_dir=ai.folder)
    blue = np.zeros((48, 64, 3), np.uint8)
    blue[..., 0] = 255
    (person,) = detector.detect(Frame("cam", 1, 0.1, blue))
    assert (person.label, person.box) == ("person", (1.0, 2.0, 30.0, 40.0))
    image, threshold = ai.images[-1]
    assert image[0, 0].tolist() == [0, 0, 255] and threshold == 0.2
    assert len(ai.images) == 2  # the first picture was a warm-up, before anything counts as watched


def test_the_pose_model_also_finds_the_points_of_the_body(ai):
    detector = RFDetrDetector("pose", weights_dir=ai.folder)
    picture = Frame("cam", 1, 0.1, np.zeros((48, 64, 3), np.uint8))
    first, second = detector.detect(picture)
    assert first.box == (1.0, 2.0, 30.0, 40.0) and second.score == 0.8
    assert first.points.shape == (17, 3) and first.points[0].tolist() == [7.0, 7.0, 0.5]
    ai.pose_model.people = 0
    assert detector.detect(picture) == []


def test_somebody_reported_twice_is_kept_once():
    def person(x, score):
        return Detection("person", score, (x, 10.0, x + 60, 190.0))

    first, twin, beside, third = person(100, 0.4), person(102, 0.9), person(130, 0.3), person(101, 0.5)
    assert without_twins([first, twin, beside, third]) == [twin, beside]
    assert without_twins([beside]) == [beside] and without_twins([]) == []


@pytest.mark.parametrize(
    ("size", "device", "gpu", "dtype"),
    [("pose", "auto", True, "half"), ("pose", "auto", False, "full"), ("pose", "cpu", True, "full"),
     ("nano", "auto", True, "full")],
)  # fmt: skip
def test_only_the_pose_model_on_a_graphics_card_uses_half_precision(ai, size, device, gpu, dtype):
    ai.gpu = gpu
    RFDetrDetector(size, weights_dir=ai.folder, device=device)
    assert ai.dtype == dtype


@pytest.mark.parametrize(
    ("device", "gpu", "threads"),
    [("auto", True, [1]), ("cuda", True, [1]), ("auto", False, []), ("cpu", True, [])],
)
def test_one_thread_is_enough_when_a_graphics_card_does_the_work(ai, device, gpu, threads):
    ai.gpu = gpu
    RFDetrDetector(weights_dir=ai.folder, device=device)
    assert ai.threads == threads
    assert ("device" in ai.options) == (device != "auto")


def test_a_missing_or_damaged_model_says_how_to_get_it(ai, tmp_path):
    with pytest.raises(FileNotFoundError, match=r"is missing; run `oculyx-bench fetch rfdetr/nano --yes`"):
        RFDetrDetector(weights_dir=tmp_path / "elsewhere")
    ai.damaged = True
    with pytest.raises(FileNotFoundError, match="is damaged; run"):
        RFDetrDetector(weights_dir=ai.folder)
    with pytest.raises(ValueError, match="non-Apache licence"):
        RFDetrDetector("2xlarge", weights_dir=ai.folder)
