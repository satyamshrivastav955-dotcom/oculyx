# Decisions

Each entry: the decision, the evidence, and its status. "Pending" means a bake-off must confirm it
before it is relied on. Sources were checked on 2026-11-03 and are linked.

## D-001 Licence: Apache-2.0 for code; Ultralytics optional
**Decided (owner, 2026-11-03).** Apache-2.0 gives a patent grant and matches the default models
(Apache-2.0). Ultralytics YOLO26 is AGPL-3.0 with a paid enterprise licence
([docs](https://docs.ultralytics.com/models/yolo26)); bundling it would force the whole project to
AGPL. It is supported as an optional extra, never in the default install.

## D-002 Default detector must be permissively licensed
**Decided.** Candidate: RF-DETR Nano/Small/Medium (Apache-2.0; XL/2XL use a different licence).
Vendor-published numbers, T4 TensorRT FP16: 48.4 / 53.0 / 54.7 COCO mAP at 2.3 / 3.5 / 4.4 ms
([repo](https://github.com/roboflow/rf-detr)). These come from Roboflow and are not independent.
**Pending:** bake-off B3 on this laptop (person recall on our own clips, FPS on the RTX 4050).

## D-003 No identity features
**Decided.** Face recognition and re-identification from ARGUS are dropped. Reasons: privacy,
the owner's requirement, and model-licence risk (InsightFace weights; unverified).

## D-004 In-process bus, MQTT as an output
**Decided, revisit if multi-node.** On one machine an asyncio bus with a SQLite outbox is simpler
and fails less. MQTT is an alert transport and Home Assistant discovery output. NATS dropped.

## D-005 Network exposure is opt-in and authenticated
**Decided and built.** Default bind `127.0.0.1`; any other host requires a token of at least 24
characters, enforced by `OculyxConfig` at load time (tests: `test_config.py`). Motivation: the
author's own Bitchat fork exposed an unauthenticated HTTP API on `0.0.0.0` (P0 audit).

## D-006 Evaluation harness first
**Built.** Event-level matching (same label, alert time inside the labelled window plus a
tolerance, one-to-one, duplicate alerts count as false positives). Metrics: precision, recall, F1,
false alerts per camera-day, alert delay. CI gates a synthetic smoke suite against a committed
baseline. The synthetic suite proves harness plumbing, not accuracy: the toy baseline scores
F1 = 1.00 on it by construction.

## D-007 Hardware probing must test providers, not list them
**Built, evidence from the dev machine (2026-11-03).** `onnxruntime` listed `CUDAExecutionProvider`,
but in a clean process it failed to load cuDNN 9 and the session ran on the CPU: 33.6 ms/frame vs
7.49 ms/frame once `torch` had been imported first (YOLOv8n FP32, synthetic input, 100 runs, RTX
4050 Laptop GPU). `oculyx doctor` therefore creates a real session and checks which provider ended up
active. The venv's plain `onnxruntime` build has no CUDA provider at all, and the doctor says so.

## D-008 The pruning claim, restated honestly
**Decided framing.** Prior ARGUS result: 39.88% visual-token reduction (39,100 to 23,505 tokens),
prefill 60.4 s to 33.1 s, on a Colab T4 with 15 GB, one 120 s mostly-static video, no accuracy
measurement. That is a best case, not a 6 GB result. Similar training-free temporal pruning exists
([TTF, arXiv 2605.07355](https://arxiv.org/html/2605.07355)), so Oculyx claims *applied and
measured in a live event loop on a 6 GB GPU*, not novelty. **Pending:** B0 (can pruning run in a
fast quantized runtime?) and B2 (does it help on event clips containing people?).

## D-009 Frigate: standalone first, sidecar in v1.1
**Decided (owner).** v1 publishes MQTT events and Home Assistant discovery. Frigate sidecar mode
follows once the core is benchmarked. Frigate 0.18.2 (released 2026-10-15) is the benchmark
baseline, run one system at a time on the same clips and settings with the hardware state recorded.

## D-010 Datasets: licence limits how we use them
**Recorded.** OmniFall's Hugging Face repo is CC-BY-NC-4.0 (checked via the HF API): evaluation
use only, never redistributed or bundled. The repo holds labels and splits plus a 9.7 GB synthetic
set; the staged datasets' videos must come from their original hosts. See
[DOWNLOAD_PLAN.md](DOWNLOAD_PLAN.md).

## D-011 Downloads are pinned by revision and verified by content hash
**Built, used 2026-11-03.** `oculyx-bench pin-hf` reads size and checksum from the Hugging Face API
(metadata only), pins each URL to the repo commit instead of `main`, and refuses to pin if the repo's
declared licence differs from the one the caller expects. Large files are verified by sha256 (from LFS
metadata); small files, which have no sha256 published, by their git blob sha1, which hashes the
content. `oculyx-bench fetch --yes` discards any file whose size or hash differs. Tier A (102 files,
13.88 GB) downloaded and re-verified: `oculyx-bench verify` reports 102 ok, 0 corrupt.
