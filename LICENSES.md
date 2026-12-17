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
| RF-DETR Nano/Small/Medium (COCO) | Apache-2.0 | [repo README](https://github.com/roboflow/rf-detr) | downloaded from `storage.googleapis.com/rfdetr/`, md5-verified |
| RF-DETR Keypoint (preview, XLarge) | Apache-2.0 per the repo README; training-data terms not yet checked | repo README | downloaded, md5-verified; not used until checked |
| RTMPose Body7 weights (via rtmlib) | disputed: trained partly on non-commercial data (MPII) | [mmpose #3275](https://github.com/open-mmlab/mmpose/issues/3275) | **not used** (D-016) |
| RF-DETR XL / 2XL | PML 1.0 | repo README | **not used** |
| Ultralytics YOLO (any version) | AGPL-3.0 / paid | [docs](https://docs.ultralytics.com/models/yolo26) | optional extra only, never bundled |
| InsightFace pretrained models | verify | n/a | **not used** (no identity features) |

## Datasets

| Dataset | Licence | Use | Status |
|---|---|---|---|
| OmniFall labels and splits (HF `simplexsigil2/omnifall`) | CC-BY-NC-4.0 | evaluation only; never redistributed | downloaded, verified (labels only; no videos) |
| GMDCSA24 v2.0 (Zenodo 10.5281/zenodo.12921216) | CC-BY-4.0 (GitHub copy: MIT) | evaluation; may be used for training with attribution | downloaded, md5-verified |
| Le2i (server refused connections on 2026-11-03), UR Fall, CAUCAFall | verify each at its host | evaluation | not downloaded |
| EDF, OCCU (Zenodo 10.5281/zenodo.15494102) | CC-BY-4.0 | evaluation | not downloaded: 16.0 GB + 10.8 GB, over budget |
| D-Fire | **no licence file in the official repo**; CC0 claimed only by secondary sources | training and evaluation | not downloaded; hosted on OneDrive |
| UCF-Crime, ShanghaiTech, Avenue | verify | anomaly evaluation | not planned for download yet (size) |
| Owner's own recordings | consent forms; never leave the machine | evaluation | protocol written |

## Tools

llama.cpp (MIT, verify), Frigate (MIT, verify; used as an unmodified benchmark baseline).
