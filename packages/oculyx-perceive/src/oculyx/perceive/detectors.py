"""Detector backends behind the `Detector` protocol. Heavy imports happen inside constructors."""

from __future__ import annotations

import logging
import os
import warnings
from pathlib import Path

import cv2
import numpy as np

from oculyx.core.types import Detection, Frame, as_box

COCO_PERSON = 1  # RF-DETR uses the 1-based COCO category ids; person is 1


class RFDetrDetector:
    """RF-DETR (Apache-2.0 sizes only: nano, small, medium)."""

    SIZES = {"nano": "RFDETRNano", "small": "RFDETRSmall", "medium": "RFDETRMedium"}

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
        weights = weights_dir / f"rf-detr-{size}.pth"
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
            self._model.inference(compile=False)  # eval mode and an inference copy
        # The first run on a GPU takes seconds. Paid here, so that it never costs the first seconds of a
        # camera that already counts as being watched.
        self.detect(Frame("warm-up", 0, 0.0, np.zeros((360, 640, 3), np.uint8)))

    def detect(self, frame: Frame) -> list[Detection]:
        rgb = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
        result = self._model.predict(rgb, threshold=self.threshold)
        out = []
        for box, score, cls in zip(result.xyxy, result.confidence, result.class_id, strict=True):
            if int(cls) == COCO_PERSON:
                out.append(Detection("person", float(score), as_box(box)))
        return out

    def close(self) -> None:
        self._model = None
