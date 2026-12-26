"""The whole product as a system under test: detector, tracker and rule, then the vision model's judgement.

Settings come from the same `OculyxConfig` the product uses, and the model sees the same pictures it would
see live. Its answers are cached per (candidate, detector, model, view, prompt), so changing only the
thresholds costs nothing.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from pathlib import Path
from typing import Any

from oculyx.bench.rule_system import RuleSystem, same_fall
from oculyx.bench.schema import ClipRecord, Prediction
from oculyx.core.config import VisionConfig
from oculyx.core.interfaces import Reasoner
from oculyx.core.types import EventCandidate, Frame
from oculyx.perceive.source import video_frames


class FullSystem:
    def __init__(
        self,
        rule: RuleSystem,
        make_reasoner: Callable[[], Reasoner],
        reasoner_name: str,
        vision: VisionConfig,
        cache_root: Path = Path("data/cache/vlm"),
    ) -> None:
        self.rule, self.vision = rule, vision
        self._make = make_reasoner
        self._reasoner: Reasoner | None = None
        s = rule.settings
        self.cache_root = (
            cache_root / f"{reasoner_name}@{s.target_fps:g}fps-{s.max_side}px" / rule.detector_key
        )
        limits = f"{vision.reject_below:g}-{vision.confirm_from:g}"
        self.name = f"{rule.name}+confirm:{reasoner_name}[{limits}]"
        self._log: list[dict] = []

    def _clip_frames(self, clip: ClipRecord, cand: EventCandidate) -> list[Frame]:
        lo, hi = cand.clip_span
        s = self.rule.settings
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

    def prepare(self, clips: list[ClipRecord]) -> None:
        self.rule.prepare(clips)

    def process_clip(self, clip: ClipRecord) -> list[Prediction]:
        preds: list[Prediction] = []
        kept: list[EventCandidate] = []
        for cand in self.rule.candidates(clip):
            # A second rule's report of a fall that already raised an alarm raises no other. If the first
            # was dismissed, the second is checked. `SceneMonitor` does the same.
            if any(same_fall(k, cand) for k in kept):
                continue
            row = self._assess(clip, cand)
            verdict = self.vision.judge(row["probability"])
            self._log.append({"clip": clip.clip_id, "ts": cand.ts_detect, "verdict": verdict, **row})
            if verdict != "rejected":
                kept.append(cand)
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
