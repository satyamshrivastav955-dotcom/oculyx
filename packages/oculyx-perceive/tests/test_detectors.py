"""The detector's own logic, with stand-ins for the AI packages, which are not installed for the tests."""

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from oculyx.core.types import Frame
from oculyx.perceive.detectors import RFDetrDetector


@pytest.fixture
def ai(monkeypatch, tmp_path):
    """Stand-ins that note what they are asked to do."""
    seen = SimpleNamespace(threads=[], images=[], options=None, damaged=False, gpu=True)

    class Model:
        def __init__(self, **options):
            seen.options = options

        def inference(self, compile):  # noqa: A002 - its real name
            pass

        def predict(self, image, threshold):
            seen.images.append((image, threshold))
            boxes = np.array([[1, 2, 30, 40], [5, 5, 9, 9]], dtype=np.float32)
            return SimpleNamespace(xyxy=boxes, confidence=np.array([0.9, 0.8]), class_id=np.array([1, 18]))

    def validate(path, strict):
        if seen.damaged:
            raise ValueError("truncated")

    cuda = SimpleNamespace(is_available=lambda: seen.gpu)
    modules = {
        "torch": SimpleNamespace(cuda=cuda, set_num_threads=seen.threads.append),
        "rfdetr": SimpleNamespace(RFDETRNano=Model),
        "rfdetr.assets": SimpleNamespace(),
        "rfdetr.assets.model_weights": SimpleNamespace(validate_pretrain_weights=validate),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    (tmp_path / "rf-detr-nano.pth").touch()
    seen.folder = tmp_path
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
