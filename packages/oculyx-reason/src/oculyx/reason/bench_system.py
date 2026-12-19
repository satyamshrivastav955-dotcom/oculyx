"""Perception candidates confirmed by the VLM, as a benchmark system.

Ablation partner of `oculyx.perceive.bench_system.PerceiveFallSystem`: same detector, tracker, rule
and cache; the only difference is that every candidate is shown to the reasoner, and only candidates
it confirms (or cannot judge, see `fail_open`) become alerts. Reasoner answers are cached per
(clip, candidate time, reasoner name), and the reasoner name includes model, precision, frame
count, resolution and prompt version.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from oculyx.core.types import EventCandidate, Frame


class ConfirmedFallSystem:
    def __init__(
        self,
        perceive_system,
        reasoner_factory,
        reasoner_name: str,
        cache_root: Path = Path("data/cache/vlm"),
        pre_s: float = 1.5,
        post_s: float = 0.5,
        decode_fps: float = 8.0,
        fail_open: bool = True,
    ) -> None:
        self.perceive = perceive_system
        self._factory, self._reasoner = reasoner_factory, None
        self.reasoner_name = reasoner_name
        self.cache_root = cache_root / reasoner_name
        self.pre_s, self.post_s, self.decode_fps, self.fail_open = pre_s, post_s, decode_fps, fail_open
        self.name = f"{perceive_system.name}+confirm:{reasoner_name}"
        self._log: list[dict] = []

    def _clip_frames(self, clip, cand: EventCandidate) -> list[Frame]:
        from oculyx.perceive.source import video_frames

        lo, hi = cand.ts_start - self.pre_s, cand.ts_detect + self.post_s
        return [
            f
            for f in video_frames(clip.path, clip.camera_id, target_fps=self.decode_fps, max_side=960)
            if lo <= f.ts <= hi
        ]

    def _assess(self, clip, cand: EventCandidate) -> dict:
        key = self.cache_root / f"{clip.clip_id}-{cand.ts_start:.3f}-{cand.ts_detect:.3f}.json"
        if key.exists():
            return json.loads(key.read_text(encoding="utf-8"))
        if self._reasoner is None:
            self._reasoner = self._factory()
        frames = self._clip_frames(clip, cand)
        a = self._reasoner.assess(cand, frames)
        row = {
            "confirmed": a.confirmed,
            "answer": a.notes,
            "latency_s": round(a.latency_s, 3),
            "visual_tokens": a.visual_tokens,
            "frames_in_window": len(frames),
        }
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_text(json.dumps(row) + "\n", encoding="utf-8")
        return row

    def process_clip(self, clip):
        from oculyx.bench.schema import Prediction

        preds = []
        for cand in self.perceive.candidates(clip):
            row = self._assess(clip, cand)
            self._log.append({"clip": clip.clip_id, "ts": cand.ts_detect, **row})
            keep = row["confirmed"] is True or (row["confirmed"] is None and self.fail_open)
            if keep:
                # An alert cannot leave before the reasoner has answered: add its measured latency.
                preds.append(Prediction("fall", cand.ts_detect + row["latency_s"], cand.confidence))
        return preds

    def stats(self) -> dict:
        lat = [r["latency_s"] for r in self._log if r["latency_s"]]
        return {
            "candidates": len(self._log),
            "confirmed": sum(r["confirmed"] is True for r in self._log),
            "rejected": sum(r["confirmed"] is False for r in self._log),
            "unanswered": sum(r["confirmed"] is None for r in self._log),
            "fail_open": self.fail_open,
            "reasoner_latency_median_s": statistics.median(lat) if lat else None,
            "reasoner_latency_max_s": max(lat) if lat else None,
            "visual_tokens_median": statistics.median([r["visual_tokens"] for r in self._log])
            if self._log
            else None,
            "assessments": self._log,
        }
