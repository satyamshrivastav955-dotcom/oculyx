# Third-party licences

Oculyx code is Apache-2.0 (see `LICENSE`). This file records every third-party model, dataset and
notable dependency, with where the licence was read. "Verify" means read at the primary source before
the item is downloaded or shipped.

## Python dependencies (installed by default)

Resolved versions are in `uv.lock`. Direct dependencies: pydantic (MIT), psutil (BSD-3-Clause),
numpy (BSD-3-Clause), opencv-python-headless (Apache-2.0 for OpenCV 4.5+; wheels bundle FFmpeg under
LGPL, verify at packaging time in P7).

## Models

| Model | Licence | Source of licence | Status |
|---|---|---|---|
| Qwen3-VL-2B-Instruct (safetensors), Qwen3-VL-2B/4B GGUF | Apache-2.0 | HF API, `cardData.license` (matched by `pin-hf`) | downloaded, verified |
| Qwen3.5-2B/4B | Apache-2.0 | HF API | proposed (Tier B) |
| Gemma 4 E2B (ggml-org GGUF) | Apache-2.0 | HF API | downloaded, verified |
| Gemma 4 E4B (ggml-org GGUF) | Apache-2.0 | HF API | proposed (Tier B) |
| SmolVLM2-2.2B (ggml-org GGUF) | Apache-2.0 | HF API | downloaded, verified |
| RF-DETR Nano/Small/Medium | Apache-2.0 | [repo README](https://github.com/roboflow/rf-detr) | proposed; weights host to confirm |
| RF-DETR XL / 2XL | PML 1.0 | repo README | **not used** |
| Ultralytics YOLO (any version) | AGPL-3.0 / paid | [docs](https://docs.ultralytics.com/models/yolo26) | optional extra only, never bundled |
| InsightFace pretrained models | verify | n/a | **not used** (no identity features) |

## Datasets

| Dataset | Licence | Use | Status |
|---|---|---|---|
| OmniFall labels and splits (HF `simplexsigil2/omnifall`) | CC-BY-NC-4.0 | evaluation only; never redistributed | downloaded, verified (labels only; no videos) |
| Le2i, UR Fall, CAUCAFall, other staged fall sets | verify each at its host | evaluation | proposed |
| D-Fire | CC0 per a secondary source; verify at the primary repo | training and evaluation | proposed |
| UCF-Crime, ShanghaiTech, Avenue | verify | anomaly evaluation | not planned for download yet (size) |
| Owner's own recordings | consent forms; never leave the machine | evaluation | protocol written |

## Tools

llama.cpp (MIT, verify), Frigate (MIT, verify; used as an unmodified benchmark baseline).
