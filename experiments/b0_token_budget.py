"""B0 spike, part 1: what visual-token budget fits a 6 GB GPU with Qwen3-VL-2B (Transformers)?

Measures, per precision and clip length: visual tokens, prefill latency, decode speed and peak
VRAM. Inputs are synthetic frames, which is valid here because token count and compute depend on
resolution and frame count, not on pixel content. It says NOTHING about pruning ratios or answer
quality; those need real clips (B2).

Run with an interpreter that has torch (CUDA), transformers and bitsandbytes:
    python -I experiments/b0_token_budget.py --out bench/results/b0_token_budget.json
"""

from __future__ import annotations

import argparse
import gc
import json
import platform
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoProcessor, BitsAndBytesConfig, Qwen3VLForConditionalGeneration

MODEL_DIR = Path("data/models/qwen3-vl-2b-hf")
PROMPT = "Describe what is happening in this video in one sentence."


def make_frames(n: int, height: int, width: int) -> np.ndarray:
    rng = np.random.default_rng(0)
    base = rng.integers(0, 255, size=(1, height, width, 3), dtype=np.uint8)
    drift = rng.integers(0, 8, size=(n, height, width, 3), dtype=np.uint8)
    return (base + drift).astype(np.uint8)  # wraps on overflow; content is irrelevant


def load(precision: str):
    kwargs = {"attn_implementation": "sdpa", "device_map": "cuda:0"}
    if precision == "nf4":
        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        )
    else:
        kwargs["dtype"] = torch.bfloat16
    return Qwen3VLForConditionalGeneration.from_pretrained(MODEL_DIR, **kwargs)


def build_inputs(processor, frames: np.ndarray, fps: float):
    messages = [{"role": "user", "content": [{"type": "video"}, {"type": "text", "text": PROMPT}]}]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    metadata = {
        "total_num_frames": len(frames),
        "fps": fps,
        "duration": len(frames) / fps,
        "frames_indices": list(range(len(frames))),
    }
    return processor(
        text=[text],
        videos=[frames],
        video_metadata=[metadata],
        do_sample_frames=False,
        return_tensors="pt",
    )


def timed_generate(model, inputs, new_tokens: int) -> float:
    torch.cuda.synchronize()
    start = time.perf_counter()
    model.generate(**inputs, max_new_tokens=new_tokens, do_sample=False)
    torch.cuda.synchronize()
    return time.perf_counter() - start


def measure(model, processor, n_frames: int, height: int, width: int) -> dict:
    frames = make_frames(n_frames, height, width)
    inputs = build_inputs(processor, frames, fps=2.0).to("cuda:0")
    tokens = int(inputs["input_ids"].shape[1])
    video_id = model.config.video_token_id
    visual = int((inputs["input_ids"] == video_id).sum())

    timed_generate(model, inputs, 1)  # warm-up
    torch.cuda.reset_peak_memory_stats()
    prefill = min(timed_generate(model, inputs, 1) for _ in range(3))
    peak = torch.cuda.max_memory_allocated() / 2**20
    total = min(timed_generate(model, inputs, 33) for _ in range(2))
    decode_time = total - prefill
    decode_tps = 32 / decode_time if decode_time > 0.05 else None
    return {
        "frames": n_frames,
        "resolution": f"{width}x{height}",
        "prompt_tokens": tokens,
        "visual_tokens": visual,
        "prefill_s": round(prefill, 3),
        "decode_tok_s": None if decode_tps is None else round(decode_tps, 1),
        "peak_vram_mb": round(peak),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("bench/results/b0_token_budget.json"))
    parser.add_argument("--frames", type=int, nargs="+", default=[1, 4, 8, 16, 32])
    parser.add_argument("--sizes", nargs="+", default=["252x448", "360x640"], help="HxW")
    parser.add_argument("--precision", choices=["bf16", "nf4"], required=True)
    parser.add_argument(
        "--vram-fraction",
        type=float,
        default=0.95,
        help="cap the allocator so exceeding VRAM is an error, not a silent spill to system RAM",
    )
    args = parser.parse_args()

    torch.cuda.set_per_process_memory_fraction(args.vram_fraction)
    processor = AutoProcessor.from_pretrained(MODEL_DIR)
    results = {
        "schema": "oculyx.b0/1",
        "model": "Qwen3-VL-2B-Instruct",
        "device": torch.cuda.get_device_name(0),
        "total_vram_mb": round(torch.cuda.get_device_properties(0).total_memory / 2**20),
        "torch": torch.__version__,
        "python": platform.python_version(),
        "runs": [],
    }
    import transformers

    results["transformers"] = transformers.__version__

    for precision in (args.precision,):
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        model = load(precision)
        weights_mb = round(torch.cuda.memory_allocated() / 2**20)
        print(f"[{precision}] weights resident: {weights_mb} MB", flush=True)
        for size in args.sizes:
            h, w = (int(x) for x in size.split("x"))
            for n in args.frames:
                row = {"precision": precision, "weights_mb": weights_mb}
                try:
                    row.update(measure(model, processor, n, h, w))
                except torch.cuda.OutOfMemoryError:
                    row.update({"frames": n, "resolution": f"{w}x{h}", "error": "CUDA out of memory"})
                    gc.collect()
                    torch.cuda.empty_cache()
                except Exception as exc:  # report, do not hide
                    row.update(
                        {"frames": n, "resolution": f"{w}x{h}", "error": f"{type(exc).__name__}: {exc}"[:300]}
                    )
                print(json.dumps(row), flush=True)
                results["runs"].append(row)
                if "error" in row:
                    break  # larger clips at this resolution will not fit either
        del model
        gc.collect()
        torch.cuda.empty_cache()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
