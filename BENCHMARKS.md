# Benchmarks

Method, hardware and results. Every number here is reproducible with the command shown. Numbers
from this file may be quoted elsewhere; anything not in this file may not.

## Method

- **Unit of evaluation:** an *event*, not a frame. A prediction is a true positive if its label
  matches an unmatched labelled event and its alert time lies in `[start - tol, end + tol]`
  (default tol = 2 s). Matching is one-to-one, so a duplicate alert for one event is a false positive.
- **Metrics:** precision, recall, F1, false alerts per camera-day, alert delay (alert time minus
  event start, on the clip's media clock). Undefined ratios are reported as `n/a`, never as 1.0 or 0.0.
- **False alerts per camera-day** scale the false alerts to 24 h of one camera. They are only
  meaningful on footage that resembles real quiet hours; clips cut around events overstate event rate.
- **Latency:** the harness currently reports media-clock delay and per-clip wall time. End-to-end
  event-to-alert wall latency (including VLM and transport) is added with those components.
- **Reporting rule:** negative results are published. Every table states suite, system, hardware tier
  and commit.

## Hardware used so far

| | |
|---|---|
| Machine | Windows 11 laptop, 13th-gen Intel i5-13450HX (16 threads), 15.7 GB RAM |
| GPU | NVIDIA GeForce RTX 4050 Laptop, 6141 MB, driver 581.86 |
| Tier (`oculyx doctor`) | `gpu-small` |

## Results

### 1. Synthetic smoke suite (harness check only)

`uv run oculyx-bench run` — 18 generated clips (360 s), system `toy-bgsub` (background subtraction,
not a product candidate), run on the machine above, 2026-11-03.

| label | TP | FP | FN | precision | recall | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 12 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 0.69 |
| fall | 3 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 0.98 |
| fire | 3 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 0.86 |
| intrusion | 6 | 0 | 0 | 1.00 | 1.00 | 1.00 | 0.0 | 0.48 |

**What this means:** the harness, matching and gate work end to end, including two hard negatives
(global brightness step, a pet-sized blob). **What it does not mean:** nothing about real-world
accuracy. The scenes are drawn rectangles and the toy system was written to pass them.

### 2. Detector micro-timing carried over from the P0 audit (not a bake-off)

YOLOv8n ONNX FP32, 640x640 synthetic input, 100 runs after 10 warm-up, ONNX Runtime 1.23.2:

| Execution | ms / frame |
|---|---|
| CUDA provider (after `import torch`) | 7.49 |
| CPU | 34.9 |
| "CUDA" in a clean process (cuDNN failed to load, silent CPU fallback) | 33.6 |

PyTorch FP16 `predict()` end to end was 12.45 ms but includes pre/post-processing, so it is **not
comparable** to the ONNX rows. This is context for D-007, not a detector comparison.

## Planned (see ROADMAP.md)

Bake-offs B0 to B10, the Frigate 0.18.2 baseline, ablations (pruning on/off, VLM confirmation
on/off, detector A vs B, tiers) and real-clip results on public datasets and the owner's own recordings.
