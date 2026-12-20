"""Detector backends behind the `Detector` protocol. Heavy imports happen inside constructors."""

from __future__ import annotations

from pathlib import Path

import cv2

from oculyx.core.types import Detection, Frame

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
        import rfdetr

        self.name = f"rfdetr-{size}"
        self.threshold = threshold
        weights = weights_dir / f"rf-detr-{size}.pth"
        if not weights.exists():
            raise FileNotFoundError(
                f"{weights} missing; run `oculyx-bench fetch rfdetr/{size} --yes` (verified download)"
            )
        chosen = {} if device == "auto" else {"device": device}
        self._model = getattr(rfdetr, self.SIZES[size])(pretrain_weights=str(weights), **chosen)
        if optimize:
            self._model.inference(compile=False)  # eval mode + inference copy; compile is a B6 question

    def detect(self, frame: Frame) -> list[Detection]:
        rgb = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
        result = self._model.predict(rgb, threshold=self.threshold)
        out = []
        for box, score, cls in zip(result.xyxy, result.confidence, result.class_id, strict=True):
            if int(cls) == COCO_PERSON:
                out.append(Detection("person", float(score), tuple(float(v) for v in box)))
        return out

    def close(self) -> None:
        self._model = None
