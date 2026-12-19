# Benchmarks

Method, hardware and results. Every number here is reproducible with the command shown. Numbers
from this file may be quoted elsewhere; anything not in this file may not.

Tables between `<!-- generated:NAME -->` markers are written by `uv run oculyx-bench report` from the
committed record `bench/records/NAME.json`; do not edit them by hand. CI fails if a table and its
record disagree (`oculyx-bench report --check`).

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

`uv run oculyx-bench run`, system `toy-bgsub` (background subtraction, not a product candidate).

<!-- generated:synthetic__toy-bgsub -->
Suite `synthetic`, system `toy-bgsub`: 18 clips, 6.0 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `526eed6-dirty`, 2026-12-16T03:11:09+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 12 | 0 | 0 | 1.00 [0.76-1.00] | 1.00 [0.76-1.00] | 1.00 | 0.0 | 0.69 |
| fall | 3 | 0 | 0 | 1.00 [0.44-1.00] | 1.00 [0.44-1.00] | 1.00 | 0.0 | 0.98 |
| fire | 3 | 0 | 0 | 1.00 [0.44-1.00] | 1.00 [0.44-1.00] | 1.00 | 0.0 | 0.86 |
| intrusion | 6 | 0 | 0 | 1.00 [0.61-1.00] | 1.00 [0.61-1.00] | 1.00 | 0.0 | 0.48 |
<!-- /generated:synthetic__toy-bgsub -->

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

### 3. B0 part 1: visual-token budget of Qwen3-VL-2B on the 6 GB card (Transformers, SDPA)

Command and environment are in the record. **Synthetic frames**: token count and compute depend on
resolution and frame count, not pixel content, so this is valid for cost and says nothing about
pruning ratio or answer quality. Prefill is the best of 3 runs. "OOM" means the 95% allocator cap was hit.

<!-- generated:b0_token_budget -->
Qwen3-VL-2B-Instruct on NVIDIA GeForce RTX 4050 Laptop GPU (6140 MB), transformers 5.14.1, torch 2.12.1+cu126, bitsandbytes 0.50.0, allocator capped at 95% of VRAM, 2026-11-03. Weights resident: bf16 4059 MB, nf4 1505 MB.

| Precision | Frames x resolution | Visual tokens | Prefill (s) | Peak VRAM (MB) |
|---|---|---|---|---|
| bf16 | 4 x 448x252 | 224 | 0.18 | 4133 |
| bf16 | 16 x 448x252 | 896 | 0.62 | 4416 |
| bf16 | 32 x 448x252 | 1792 | 1.51 | 5018 |
| bf16 | 64 x 448x252 | | OOM | |
| bf16 | 4 x 640x360 | 440 | 0.26 | 4201 |
| bf16 | 16 x 640x360 | 1760 | 1.39 | 4942 |
| bf16 | 32 x 640x360 | | OOM | |
| bf16 | 4 x 1280x720 | 1760 | 1.52 | 4913 |
| bf16 | 16 x 1280x720 | | OOM | |
| nf4 | 4 x 448x252 | 224 | 0.34 | 1590 |
| nf4 | 16 x 448x252 | 896 | 0.69 | 1860 |
| nf4 | 32 x 448x252 | 1792 | 1.63 | 2466 |
| nf4 | 64 x 448x252 | 3584 | 4.47 | 4466 |
| nf4 | 4 x 640x360 | 440 | 0.29 | 1650 |
| nf4 | 16 x 640x360 | 1760 | 1.44 | 2391 |
| nf4 | 32 x 640x360 | 3520 | 4.14 | 4206 |
| nf4 | 64 x 640x360 | | OOM | |
| nf4 | 4 x 1280x720 | 1760 | 1.55 | 2359 |
| nf4 | 16 x 1280x720 | | OOM | |
<!-- /generated:b0_token_budget -->

What this shows (and does not):
- **Cost grows faster than linearly.** Doubling visual tokens from about 1800 to about 3500 raised NF4
  prefill from 1.6 s to 4.1-4.5 s and peak VRAM by about 1.7-2.0 GB.
- **On a 6 GB card, bf16 tops out near 1800 visual tokens** (32 frames at 448x252, 16 at 640x360, 4 at
  1280x720), before any detector shares the GPU. NF4 reaches about 3500 but is not faster at equal tokens.
- **A short event clip is already cheap.** 4 frames at 640x360 prefill in 0.26 s. At that size, generating
  the ~40-token answer (about 2 s at 20 tokens/s) costs more than reading the video. So pruning is worth
  building for *longer or higher-resolution clips*, not for 8-frame 360p clips. **Not yet tested:** whether
  pruned clips keep answer quality; that needs real clips.
- **Windows hides running out of VRAM.** In an uncapped first run, bf16 at 3584 tokens reported a peak of
  7017 MB on a 6141 MB card and a 44 s prefill (about 30x slower): the driver silently spilled to system
  RAM. Oculyx must cap the allocator or check headroom before every VLM call; see D-012.

### 4. Falls on real video: GMDCSA24, box rule vs box rule + VLM confirmation

**Data.** GMDCSA24 v2.0 (CC-BY-4.0): 160 short clips of 4 adults in home-like rooms, 78 falls and 82
everyday-activity clips (sitting, lying down on a bed, bending). Fall windows come from OmniFall's
class-1 labels (CC-BY-NC-4.0, evaluation only). **Split fixed before any result was seen:** OmniFall's
cross-subject split; subjects 1-3 are used for development, subject 4 is held out and run once.

**Systems.** Both use RF-DETR Nano (COCO, threshold 0.4) at 10 analysed frames per second, the in-house
IoU tracker and the box-geometry fall rule with default parameters, which were not tuned on these clips.
"+ VLM" shows every fall candidate (1.5 s before to 0.5 s after) as 8 frames at 640 px to
Qwen3-VL-2B (bf16, Transformers) with prompt `fall-confirm-v1`; only "yes" answers alert.

**Read with care.** These are short staged clips, so false alerts per camera-day are extrapolated from
about 17 minutes of event-dense footage and are not a field estimate. Two missed falls begin in the
first frame of their clip, so the rule had no standing reference; they are counted as misses.

#### Development subjects 1-3

<!-- generated:gmdcsa24-dev__box -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox+rfdetr-nano-t0.4@10fps`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `526eed6-dirty`, 2026-12-16T03:40:04+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 52 | 8 | 9 | 0.87 [0.76-0.93] | 0.85 [0.74-0.92] | 0.86 | 692.1 | 2.26 |
| fall | 52 | 8 | 9 | 0.87 [0.76-0.93] | 0.85 [0.74-0.92] | 0.86 | 692.1 | 2.26 |
<!-- /generated:gmdcsa24-dev__box -->

<!-- generated:gmdcsa24-dev__box+vlm -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox+rfdetr-nano-t0.4@10fps+confirm:qwen3vl-2b-bf16-f8-s640-fall-confirm-v1`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `526eed6-dirty`, 2026-12-16T03:48:41+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 51 | 4 | 10 | 0.93 [0.83-0.97] | 0.84 [0.72-0.91] | 0.88 | 346.1 | 2.91 |
| fall | 51 | 4 | 10 | 0.93 [0.83-0.97] | 0.84 [0.72-0.91] | 0.88 | 346.1 | 2.91 |

Reasoner: 60 candidates, 55 confirmed, 5 rejected, 0 unanswered (fail-open: True); median 0.56 s, max 2.81 s per check; median 880 visual tokens.
<!-- /generated:gmdcsa24-dev__box+vlm -->

#### Held-out subject 4 (run once, configuration frozen beforehand)

<!-- generated:gmdcsa24-test__box -->
Suite `gmdcsa24[subject=4]`, system `fall-bbox+rfdetr-nano-t0.4@10fps`: 37 clips, 4.8 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `526eed6-dirty`, 2026-12-16T03:46:53+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 14 | 5 | 3 | 0.74 [0.51-0.88] | 0.82 [0.59-0.94] | 0.78 | 1494.5 | 1.86 |
| fall | 14 | 5 | 3 | 0.74 [0.51-0.88] | 0.82 [0.59-0.94] | 0.78 | 1494.5 | 1.86 |
<!-- /generated:gmdcsa24-test__box -->

<!-- generated:gmdcsa24-test__box+vlm -->
Suite `gmdcsa24[subject=4]`, system `fall-bbox+rfdetr-nano-t0.4@10fps+confirm:qwen3vl-2b-bf16-f8-s640-fall-confirm-v1`: 37 clips, 4.8 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `526eed6-dirty`, 2026-12-16T03:48:48+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 14 | 4 | 3 | 0.78 [0.55-0.91] | 0.82 [0.59-0.94] | 0.80 | 1195.6 | 2.39 |
| fall | 14 | 4 | 3 | 0.78 [0.55-0.91] | 0.82 [0.59-0.94] | 0.80 | 1195.6 | 2.39 |

Reasoner: 19 candidates, 18 confirmed, 1 rejected, 0 unanswered (fail-open: True); median 0.55 s, max 3.41 s per check; median 880 visual tokens.
<!-- /generated:gmdcsa24-test__box+vlm -->

**What this shows.** The box rule alone finds most falls on unseen data. VLM confirmation removed half
the false alerts on the development subjects but only one of five on the held-out subject, still
confirmed three of the five development clips where someone deliberately lies down on a bed, and adds its own latency
to every alert. With 17 held-out falls the confidence intervals of the two configurations overlap
almost completely, so **neither a gain nor a loss from VLM confirmation is established yet**.
Alert delay includes the reasoner's measured time; the first check of a run also pays model warm-up.

**Tolerance matters.** The rule waits for stillness, so its alerts usually arrive just after the labelled
fall ends. On subjects 1-3 the box rule scores 14 of 61 falls at +/-0 s, 46 at +/-1 s and 52 at +/-2 s
(the default). Throughput stored in the records mostly reflects cached model outputs; do not quote it.

### 5. Choosing the configuration `oculyx run` uses (development subjects 1-3 only)

Subject 4 was already used once, so it was not run again. **These choices were made on the same clips
they are scored on**, so read them as reasons for a default, not as proof of improvement.

Lower detector cutoff (0.15 instead of 0.4), which gives the tracker the low-confidence boxes its second
stage was written for. One more fall found, no extra false alerts:

<!-- generated:gmdcsa24-dev__box-t015 -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox+rfdetr-nano-t0.15@10fps`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `5c9c9d3`, 2026-12-24T10:52:34+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 53 | 8 | 8 | 0.87 [0.76-0.93] | 0.87 [0.76-0.93] | 0.87 | 692.1 | 2.23 |
| fall | 53 | 8 | 8 | 0.87 [0.76-0.93] | 0.87 [0.76-0.93] | 0.87 | 692.1 | 2.23 |
<!-- /generated:gmdcsa24-dev__box-t015 -->

NF4 instead of bf16 weights for the VLM, at the old cutoff. Same falls kept, two fewer false alerts:

<!-- generated:gmdcsa24-dev__box+vlm-nf4 -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox+rfdetr-nano-t0.4@10fps+confirm:qwen3vl-2b-nf4-f8-s640-fall-confirm-v1`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `5c9c9d3`, 2026-12-24T10:54:18+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 51 | 2 | 10 | 0.96 [0.87-0.99] | 0.84 [0.72-0.91] | 0.89 | 173.0 | 2.83 |
| fall | 51 | 2 | 10 | 0.96 [0.87-0.99] | 0.84 [0.72-0.91] | 0.89 | 173.0 | 2.83 |

Reasoner: 60 candidates, 53 confirmed, 7 rejected, 0 unanswered (fail-open: True); median 0.47 s, max 2.42 s per check; median 880 visual tokens.
<!-- /generated:gmdcsa24-dev__box+vlm-nf4 -->

Both together, which was the default until section 6:

<!-- generated:gmdcsa24-dev__shipped -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox+rfdetr-nano-t0.15@10fps+confirm:qwen3vl-2b-nf4-f8-s640-fall-confirm-v1`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `95e49f1`, 2026-12-24T10:55:17+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 51 | 3 | 10 | 0.94 [0.85-0.98] | 0.84 [0.72-0.91] | 0.89 | 259.6 | 2.71 |
| fall | 51 | 3 | 10 | 0.94 [0.85-0.98] | 0.84 [0.72-0.91] | 0.89 | 259.6 | 2.71 |

Reasoner: 61 candidates, 54 confirmed, 7 rejected, 0 unanswered (fail-open: True); median 0.47 s, max 2.42 s per check; median 880 visual tokens.
<!-- /generated:gmdcsa24-dev__shipped -->

On one 14.7 s clip, whole-GPU memory peaked at 2.3 GB with NF4 and 4.8 GB with bf16, and the slowest 5% of
frames took 56 ms and 141 ms while the VLM was working. One run each, so indicative only.

**Recovery.** No GMDCSA24 clip shows anyone getting up after a fall, so real recoveries cannot be scored.
False ones can: of 52 incidents on subjects 1-3 (cutoff 0.4), none was wrongly marked recovered
(`python -m oculyx.bench.outcomes --suite-dir data/suites/gmdcsa24 --where-not subject=4`). The footage after
each fall is only a few seconds. A fall clip played forwards and then backwards was reported as a recovery at
the right moment, which shows the path works and nothing more.

**Descriptions can contradict verdicts.** On that clip bf16 answered "yes, a fall" and then described "a floor
exercise". Descriptions are stored as the model's words, not as fact.

### 6. Fewer missed falls: rule version 2 (development subjects 1-3 only)

Each fall missed by the rule in section 5 was traced frame by frame, and the rule gained three mechanisms.
**They were designed by looking at these same clips, so the scores below are optimistic.** They show that the
known failures are fixed, not how the rule does on new people. Subject 4 was not run.

| Mechanism, added alone to the old rule | Falls found of 61 | False alerts | Why the old rule missed them |
|---|---|---|---|
| none | 53 | 8 | |
| a new track nearby inherits a lost track's history | 55 | 8 | the tracker lost the person mid-fall |
| top edge falling by 30% of body length counts as a drop | 56 | 8 | already seated or leaning: no upright box |
| dropping, then unseen for 1 s inside the picture | 55 | 8 | the detector did not recognise a body on the floor |
| all three | 59 | 9 | |

Rule alone:

<!-- generated:gmdcsa24-dev__box-v2 -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox-v2+rfdetr-nano-t0.15@10fps`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `b123bce`, 2026-12-24T11:58:08+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 59 | 9 | 2 | 0.87 [0.77-0.93] | 0.97 [0.89-0.99] | 0.91 | 778.7 | 2.22 |
| fall | 59 | 9 | 2 | 0.87 [0.77-0.93] | 0.97 [0.89-0.99] | 0.91 | 778.7 | 2.22 |
<!-- /generated:gmdcsa24-dev__box-v2 -->

With the vision model, which is what `oculyx run` and `oculyx serve` do by default:

<!-- generated:gmdcsa24-dev__shipped-v2 -->
Suite `gmdcsa24[!subject=4]`, system `fall-bbox-v2+rfdetr-nano-t0.15@10fps+confirm:qwen3vl-2b-nf4-f8-s640-fall-confirm-v1`: 123 clips, 16.6 min of footage, tolerance +/-2.0 s. NVIDIA GeForce RTX 4050 Laptop GPU, tier `gpu-small`, commit `b123bce`, 2026-12-24T12:01:12+00:00.

| label | TP | FP | FN | precision [95% CI] | recall [95% CI] | F1 | FP / camera-day | median delay (s) |
|---|---|---|---|---|---|---|---|---|
| all | 56 | 3 | 5 | 0.95 [0.86-0.98] | 0.92 [0.82-0.96] | 0.93 | 259.6 | 2.71 |
| fall | 56 | 3 | 5 | 0.95 [0.86-0.98] | 0.92 [0.82-0.96] | 0.93 | 259.6 | 2.71 |

Reasoner: 68 candidates, 59 confirmed, 9 rejected, 0 unanswered (fail-open: True); median 0.60 s, max 2.48 s per check; median 880 visual tokens.
<!-- /generated:gmdcsa24-dev__shipped-v2 -->

- **Sensitivity.** With all three on, 57 to 60 falls are found and 8 to 11 false alerts raised as the 30% is
  varied from 15% to 50%. Changing the 1 s wait (0.5-2 s) or the 2 s track memory (0.5-3 s) changes nothing.
  At detector cutoff 0.4 the result is the same, 59 and 9.
- **Gains by subject** (rule alone): 15 to 16 of 16, 22 to 23 of 24, 16 to 20 of 21. The seated-fall gain comes
  from subject 3 only.
- **The one new false alert** is a clip of someone collapsing onto a bed. The dataset files it under falls; the
  labels used here do not mark it. It is counted as false, and the vision model rejects it.
- **The five falls still lost:** two are rejected by the vision model, one is confirmed but its alert comes 0.5 s
  after the allowed window, one clip ends before the person has lain still long enough, and one is a sideways
  topple from sitting on the floor, which hardly lowers the box.
- **False recoveries:** none in 59 incidents.
- The negatives are 62 short clips. A person who crouches quickly behind furniture could now raise a candidate;
  no clip tests that. Everyday footage has to.
