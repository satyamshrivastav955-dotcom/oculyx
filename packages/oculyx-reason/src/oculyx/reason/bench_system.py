"""The product's fall pipeline as a benchmark system: perception, then the vision model's judgement.

Settings come from the same `OculyxConfig` the product uses, and the model sees the same pictures it would
see live. Its answers are cached per (candidate, model, view, prompt), so changing only the thresholds
costs nothing.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from oculyx.core.config import VisionConfig
from oculyx.core.interfaces import Reasoner
from oculyx.core.types import EventCandidate, Frame

if TYPE_CHECKING:  # the benchmark package is not installed with the product
    from oculyx.bench.schema import ClipRecord, Prediction

PRE_S, POST_S = 1.5, 0.5  # the clip around a candidate; oculyx.app.run cuts the same one


class ConfirmedFallSystem:
    def __init__(
        self,
        perceive: Any,
        make_reasoner: Callable[[], Reasoner],
        reasoner_name: str,
        vision: VisionConfig,
        cache_root: Path = Path("data/cache/vlm"),
    ) -> None:
        self.perceive, self.vision = perceive, vision
        self._make = make_reasoner
        self._reasoner: Reasoner | None = None
        s = perceive.settings
        self.cache_root = cache_root / f"{reasoner_name}@{s.target_fps:g}fps-{s.max_side}px"
        limits = f"{vision.reject_below:g}-{vision.confirm_from:g}"
        self.name = f"{perceive.name}+confirm:{reasoner_name}[{limits}]"
        self._log: list[dict] = []

    def _clip_frames(self, clip: ClipRecord, cand: EventCandidate) -> list[Frame]:
        from oculyx.perceive.source import video_frames

        lo, hi = cand.ts_start - PRE_S, cand.ts_detect + POST_S
        s = self.perceive.settings
        out = []
        for f in video_frames(clip.path, clip.camera_id, target_fps=s.target_fps, max_side=s.max_side):
            if f.ts > hi:
                break
            if f.ts >= lo:
                out.append(f)
        return out

    def _assess(self, clip: ClipRecord, cand: EventCandidate) -> dict[str, Any]:
        key = self.cache_root / f"{clip.clip_id}-{cand.ts_start:.3f}-{cand.ts_detect:.3f}.json"
        if key.exists():
            known: dict[str, Any] = json.loads(key.read_text(encoding="utf-8"))
            return known
        if self._reasoner is None:
            self._reasoner = self._make()
        a = self._reasoner.assess(cand, self._clip_frames(clip, cand))
        row = {
            "probability": a.probability,
            "note": a.note,
            "latency_s": round(a.latency_s, 3),
            "visual_tokens": a.visual_tokens,
        }
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_text(json.dumps(row) + "\n", encoding="utf-8")
        return row

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        from oculyx.bench.schema import Prediction

        preds = []
        for cand in self.perceive.candidates(clip):
            row = self._assess(clip, cand)
            verdict = self.vision.judge(row["probability"])
            self._log.append({"clip": clip.clip_id, "ts": cand.ts_detect, "verdict": verdict, **row})
            if verdict != "rejected":
                # An alert cannot leave before the model has answered: add its measured latency.
                preds.append(Prediction("fall", cand.ts_detect + row["latency_s"], cand.confidence))
        return preds

    def stats(self) -> dict:
        lat = [r["latency_s"] for r in self._log]
        verdicts = [r["verdict"] for r in self._log]
        return {
            "candidates": len(self._log),
            "confirmed": verdicts.count("confirmed"),
            "unconfirmed": verdicts.count("unconfirmed"),
            "rejected": verdicts.count("rejected"),
            "reasoner_latency_median_s": statistics.median(lat) if lat else None,
            "reasoner_latency_max_s": max(lat) if lat else None,
            "visual_tokens_median": statistics.median(r["visual_tokens"] for r in self._log) if lat else None,
            "assessments": self._log,
        }
