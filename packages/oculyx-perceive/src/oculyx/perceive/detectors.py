"""Detector backends behind the `Detector` protocol. Heavy imports happen inside constructors."""

from __future__ import annotations

import logging
import os
import warnings
from pathlib import Path

import cv2
import numpy as np

from oculyx.core.types import Detection, Frame, as_box
from oculyx.perceive.tracking import iou_matrix

COCO_PERSON = 1  # RF-DETR uses the 1-based COCO category ids; person is 1


TWIN_IOU = 0.8


def without_twins(people: list[Detection]) -> list[Detection]:
    """In four of ten pictures the pose model reports somebody twice, with almost the same box. Only the surer
    one is kept. Two people who stand close together overlap far less."""
    if len(people) < 2:
        return people
    boxes = np.array([d.box for d in people])
    same = iou_matrix(boxes, boxes) >= TWIN_IOU
    kept: list[int] = []
    for i in sorted(range(len(people)), key=lambda i: -people[i].score):
        if not same[i, kept].any():
            kept.append(i)
    return [people[i] for i in sorted(kept)]


class RFDetrDetector:
    """RF-DETR (Apache-2.0 models only). "pose" also finds 17 points of each body, for the posture rule."""

    SIZES = {
        "nano": "RFDETRNano",
        "small": "RFDETRSmall",
        "medium": "RFDETRMedium",
        "pose": "RFDETRKeypointPreview",
    }
    FILES = {"pose": "rf-detr-keypoint-preview-xlarge.pth"}

    def __init__(
        self,
        size: str = "nano",
        threshold: float = 0.4,
        optimize: bool = True,
        weights_dir: Path = Path("data/models/rfdetr"),
        device: str = "auto",
    ) -> None:
        if size not in self.SIZES:
            raise ValueError(f"size must be one of {sorted(self.SIZES)}; XL/2XL use a non-Apache licence")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # read at import: never ask the internet for a model
        warnings.filterwarnings("ignore", r".*torch\.jit\.script", FutureWarning)
        import rfdetr
        import torch
        from rfdetr.assets.model_weights import validate_pretrain_weights

        # It reports things that are normal here, on every start. The import sets a level of its own.
        logging.getLogger("rf-detr").setLevel(logging.ERROR)
        self.name = f"rfdetr-{size}"
        self.threshold = threshold
        weights = weights_dir / self.file(size)
        get = f"run `oculyx-bench fetch rfdetr/{size} --yes` (verified download)"
        if not weights.exists():
            raise FileNotFoundError(f"{weights} is missing; {get}")
        try:
            validate_pretrain_weights(str(weights), strict=True)
        except ValueError as exc:  # rfdetr would download a file that it cannot read again, by itself
            raise FileNotFoundError(f"{weights} is damaged; {get}") from exc
        if device != "cpu" and torch.cuda.is_available():
            # The graphics card does the work. PyTorch's other threads would only wait for the next picture,
            # and they do that by spinning: nine processor cores were busy instead of a third of one.
            torch.set_num_threads(1)
        chosen = {} if device == "auto" else {"device": device}
        self._model = getattr(rfdetr, self.SIZES[size])(pretrain_weights=str(weights), **chosen)
        if optimize:
            # Eval mode and an inference copy. Half precision makes the pose model a third faster and moves
            # its points by 0.1 pixels.
            half = size == "pose" and device != "cpu" and torch.cuda.is_available()
            self._model.inference(compile=False, dtype=torch.float16 if half else torch.float32)
        # The first run on a GPU takes seconds. Paid here, so that it never costs the first seconds of a
        # camera that already counts as being watched.
        self.detect(Frame("warm-up", 0, 0.0, np.zeros((360, 640, 3), np.uint8)))

    @classmethod
    def file(cls, size: str) -> str:
        return cls.FILES.get(size, f"rf-detr-{size}.pth")

    def detect(self, frame: Frame) -> list[Detection]:
        rgb = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
        result = self._model.predict(rgb, threshold=self.threshold)
        if self.name == "rfdetr-pose":  # the model knows nothing but people
            if not len(result.xy):
                return []
            points = np.concatenate([result.xy, result.keypoint_confidence[..., None]], -1, dtype=np.float32)
            people = zip(result.data["xyxy"], result.detection_confidence, points, strict=True)
            return without_twins([Detection("person", float(s), as_box(b), p) for b, s, p in people])
        out = []
        for box, score, cls in zip(result.xyxy, result.confidence, result.class_id, strict=True):
            if int(cls) == COCO_PERSON:
                out.append(Detection("person", float(score), as_box(box)))
        return out

    def close(self) -> None:
        self._model = None
