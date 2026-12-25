"""Qwen3-VL through Transformers, under a hard memory limit (D-024).

A check has two steps. `assess` asks one yes/no question and reads the model's probability of "yes" from
its first output token, so the verdict costs a single forward pass. `describe` continues the same
conversation from the cached context, so the video is not processed a second time.

`matches` is for searching: it asks the same kind of yes/no question about saved descriptions. It works in
batches and lets go of the model after each, so a possible fall waits for one batch at most.
"""

from __future__ import annotations

import gc
import logging
import os
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from oculyx.core.types import Assessment, EventCandidate, EventKind, Frame
from oculyx.reason.prompts import CLOSE_UP, CONFIRM, DESCRIBE, MATCH, PROMPT_VERSION
from oculyx.reason.views import ViewConfig, build

log = logging.getLogger(__name__)
ANSWERED = 0.5  # below this much probability on yes and no together, the model did not answer
BATCH = 32  # descriptions judged at once, about half a second


def reasoner_name(precision: str, view: ViewConfig) -> str:
    """Everything that changes the model's answers, for cache keys and records."""
    return f"qwen3vl-2b-{precision}-{view.key}-{PROMPT_VERSION}"


class TransformersReasoner:
    def __init__(
        self,
        model_dir: Path = Path("data/models/qwen3-vl-2b-hf"),
        precision: str = "nf4",
        view: ViewConfig | None = None,
        vram_fraction: float = 0.9,
    ) -> None:
        os.environ.setdefault("HF_HUB_OFFLINE", "1")  # read at import: never ask the internet for a model
        logging.getLogger("torch.utils.flop_counter").setLevel(logging.ERROR)  # no "triton" is normal
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        from transformers.utils.logging import disable_progress_bar

        disable_progress_bar()
        if not torch.cuda.is_available():
            raise RuntimeError("the vision model needs an NVIDIA GPU")
        self.view = view or ViewConfig()
        self.name = reasoner_name(precision, self.view)
        torch.cuda.set_per_process_memory_fraction(vram_fraction)
        kwargs: dict[str, Any] = {"attn_implementation": "sdpa", "device_map": "cuda:0"}
        if precision == "nf4":
            from transformers import BitsAndBytesConfig

            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16
            )
        else:
            kwargs["dtype"] = torch.bfloat16
        self._torch = torch
        self._processor = AutoProcessor.from_pretrained(model_dir)
        self._model: Any = Qwen3VLForConditionalGeneration.from_pretrained(model_dir, **kwargs)
        self._model.eval()
        self._yes, self._no = self._answer_ids("yes"), self._answer_ids("no")
        self._context: tuple[Sequence[Frame], list[dict], Any, Any] | None = None
        self._busy = threading.Lock()  # one call at a time: watching and searching share the model
        self._warm_up()

    def _warm_up(self) -> None:
        """The first check takes up to three times as long as the others. In a home it may well be about a
        real fall, so it is spent on black pictures while the model is loading."""
        blank = np.zeros((360, 640, 3), np.uint8)
        clip = [Frame("warm-up", i, i / 10, blank) for i in range(30)]
        self.assess(EventCandidate("warm-up", EventKind.FALL, 1.5, 2.5, 1.0), clip)
        self._context = None

    def _answer_ids(self, word: str) -> list[int]:
        encode = self._processor.tokenizer.encode
        forms = (word, word.capitalize(), word.upper(), f" {word}", f" {word.capitalize()}")
        return sorted({ids[0] for f in forms if len(ids := encode(f, add_special_tokens=False)) == 1})

    def _render(self, messages: list[dict]) -> str:
        text: str = self._processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        return text

    def _encode(self, messages: list[dict], videos: list[np.ndarray], span: float) -> Any:
        meta = [
            {
                "total_num_frames": len(v),
                "fps": len(v) / span,
                "duration": span,
                "frames_indices": list(range(len(v))),
            }
            for v in videos
        ]
        return self._processor(
            text=[self._render(messages)],
            videos=videos,
            video_metadata=meta,
            do_sample_frames=False,
            cap_pixels_per_frame=False,
            return_tensors="pt",
        ).to("cuda:0")

    def yes_probability(
        self, clip: Sequence[Frame], videos: list[np.ndarray], question: str
    ) -> tuple[float | None, int]:
        """The model's own probability of "yes" against "no" (not calibrated), and the visual tokens used.
        None if it wanted to say something else."""
        content = [{"type": "video"} for _ in videos]
        if len(videos) > 1:
            question = f"{CLOSE_UP} {question}"
        messages = [{"role": "user", "content": [*content, {"type": "text", "text": question}]}]
        span = max(clip[-1].ts - clip[0].ts, 1e-3)
        inputs = self._encode(messages, videos, span)
        visual = int((inputs["input_ids"] == self._model.config.video_token_id).sum())
        with self._torch.inference_mode():
            out = self._model.generate(
                **inputs,
                max_new_tokens=1,
                do_sample=False,
                output_logits=True,
                return_dict_in_generate=True,
            )
        probs = out.logits[0][0].float().softmax(-1)
        yes, no = float(probs[self._yes].sum()), float(probs[self._no].sum())
        answer = {"role": "assistant", "content": [{"type": "text", "text": "yes" if yes >= no else "no"}]}
        self._context = (clip, [*messages, answer], inputs["input_ids"], out.past_key_values)
        return (yes / (yes + no) if yes + no >= ANSWERED else None), visual

    def assess(self, candidate: EventCandidate, clip: Sequence[Frame]) -> Assessment:
        start = time.perf_counter()
        try:
            videos = build(clip, candidate.evidence.get("region"), self.view)
            with self._busy:
                self._context = None
                p, visual = self.yes_probability(clip, videos, CONFIRM[candidate.kind])
            note = "" if p is not None else "the vision model gave no clear answer"
        except self._torch.cuda.OutOfMemoryError:
            self._free()
            p, visual, note = None, 0, "not enough GPU memory for the vision model"
        return Assessment(p, self.name, time.perf_counter() - start, visual, note)

    def describe(self, clip: Sequence[Frame], max_new_tokens: int = 60) -> str:
        """What happened in the clip that was just assessed. Empty if there is nothing to continue."""
        context, self._context = self._context, None
        if context is None or context[0] is not clip:
            return ""
        _, turns, seen, cache = context
        # Everything up to the answer is cached; only the answer and the new question are processed.
        turns = [*turns, {"role": "user", "content": [{"type": "text", "text": DESCRIBE}]}]
        rest = self._render(turns).removeprefix(self._render(turns[:1]))
        new = self._processor.tokenizer(rest, add_special_tokens=False, return_tensors="pt")["input_ids"]
        ids = self._torch.cat([seen, new.to(seen.device)], dim=1)
        try:
            with self._busy, self._torch.inference_mode():
                out = self._model.generate(
                    input_ids=ids,
                    attention_mask=self._torch.ones_like(ids),
                    past_key_values=cache,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                )
        except self._torch.cuda.OutOfMemoryError:
            self._free()
            return ""
        text: str = self._processor.batch_decode(out[:, ids.shape[1] :], skip_special_tokens=True)[0]
        return whole_sentences(text)

    def matches(self, question: str, texts: Sequence[str]) -> list[float]:
        """For each description, the model's probability that it is what `question` looks for."""
        out: list[float] = []
        for i in range(0, len(texts), BATCH):
            asked = [MATCH.format(text=t, question=question) for t in texts[i : i + BATCH]]
            turns = [[{"role": "user", "content": [{"type": "text", "text": a}]}] for a in asked]
            inputs = self._processor.tokenizer(
                [self._render(t) for t in turns], padding=True, padding_side="left", return_tensors="pt"
            ).to("cuda:0")
            with self._busy, self._torch.inference_mode():
                logits = self._model(**inputs, use_cache=False, logits_to_keep=1).logits[:, -1]
            time.sleep(0.005)  # whoever waits for the model goes first
            probs = logits.float().softmax(-1)
            yes, no = probs[:, self._yes].sum(-1), probs[:, self._no].sum(-1)
            out += (yes / (yes + no)).tolist()
        return out

    def _free(self) -> None:
        self._context = None
        gc.collect()
        self._torch.cuda.empty_cache()

    def close(self) -> None:
        with self._busy:
            self._model = None
        self._free()  # the model holds reference cycles, which keep its GPU memory


def whole_sentences(text: str) -> str:
    """Without the sentence that the length limit cut off, if there is a whole one before it."""
    text = text.strip()
    end = max(text.rfind(mark) for mark in ".!?")
    return text[: end + 1] or text
