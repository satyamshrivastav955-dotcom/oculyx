"""Research reasoner: Qwen3-VL through Transformers, under a hard VRAM cap (D-012).

This is the research path (D-014): it exists to measure what VLM confirmation buys and, later, to host
token pruning. The shipped reasoner will call llama.cpp over HTTP with the same prompts.
"""

from __future__ import annotations

import gc
import time
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from oculyx.core.types import Assessment, EventCandidate, Frame, Severity
from oculyx.reason.prompts import CONFIRM, DESCRIBE, PROMPT_VERSION, parse_yes_no


def sample_evenly(frames: Sequence[Frame], n: int) -> list[Frame]:
    if len(frames) <= n:
        return list(frames)
    idx = np.linspace(0, len(frames) - 1, n).round().astype(int)
    return [frames[i] for i in idx]


class TransformersReasoner:
    def __init__(
        self,
        model_dir: Path = Path("data/models/qwen3-vl-2b-hf"),
        precision: str = "bf16",
        frames: int = 8,
        max_side: int = 640,
        vram_fraction: float = 0.9,
        describe: bool = False,
    ) -> None:
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

        self.frames, self.max_side, self.describe = frames, max_side, describe
        self.name = f"qwen3vl-2b-{precision}-f{frames}-s{max_side}-{PROMPT_VERSION}"
        torch.cuda.set_per_process_memory_fraction(vram_fraction)
        kwargs = {"attn_implementation": "sdpa", "device_map": "cuda:0"}
        if precision == "nf4":
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16
            )
        else:
            kwargs["dtype"] = torch.bfloat16
        self._torch = torch
        self._processor = AutoProcessor.from_pretrained(model_dir)
        self._model = Qwen3VLForConditionalGeneration.from_pretrained(model_dir, **kwargs)
        self._model.eval()

    def _prepare(self, clip: Sequence[Frame]) -> np.ndarray:
        import cv2

        out = []
        for f in sample_evenly(clip, self.frames):
            img = f.image
            h, w = img.shape[:2]
            scale = min(1.0, self.max_side / max(h, w))
            if scale < 1:
                img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
            out.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if len(out) % 2:  # Qwen3-VL merges frames in pairs; duplicate the last to keep the clip whole
            out.append(out[-1])
        return np.stack(out)

    def ask(self, clip: Sequence[Frame], question: str, max_new_tokens: int = 4) -> tuple[str, int, float]:
        """Returns (answer text, visual tokens, seconds)."""
        torch = self._torch
        frames = self._prepare(clip)
        span = max(clip[-1].ts - clip[0].ts, 1e-3)
        fps = len(frames) / span
        messages = [{"role": "user", "content": [{"type": "video"}, {"type": "text", "text": question}]}]
        text = self._processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        meta = {
            "total_num_frames": len(frames),
            "fps": fps,
            "duration": span,
            "frames_indices": list(range(len(frames))),
        }
        inputs = self._processor(
            text=[text], videos=[frames], video_metadata=[meta], do_sample_frames=False, return_tensors="pt"
        ).to("cuda:0")
        visual = int((inputs["input_ids"] == self._model.config.video_token_id).sum())
        torch.cuda.synchronize()
        start = time.perf_counter()
        with torch.inference_mode():
            out = self._model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - start
        answer = self._processor.batch_decode(
            out[:, inputs["input_ids"].shape[1] :], skip_special_tokens=True
        )[0].strip()
        return answer, visual, elapsed

    def assess(self, candidate: EventCandidate, clip: Sequence[Frame]) -> Assessment:
        question = CONFIRM[candidate.kind]
        try:
            answer, visual, elapsed = self.ask(clip, question)
            description = ""
            if self.describe:
                description, _, extra = self.ask(clip, DESCRIBE, max_new_tokens=48)
                elapsed += extra
        except self._torch.cuda.OutOfMemoryError:
            self._torch.cuda.empty_cache()
            return Assessment(
                None, "", Severity.WARNING, candidate.confidence, notes="reasoner out of memory"
            )
        verdict = parse_yes_no(answer)
        return Assessment(
            confirmed=verdict,
            description=description,
            severity=Severity.CRITICAL if verdict else Severity.NOTICE,
            confidence=candidate.confidence,
            latency_s=elapsed,
            model=self.name,
            visual_tokens=visual,
            notes=answer[:80],
        )

    def close(self) -> None:
        self._model = None
        gc.collect()  # the model holds reference cycles, which keep its GPU memory
        self._torch.cuda.empty_cache()
