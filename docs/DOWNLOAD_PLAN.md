# Download plan

**Status (2026-11-03): Tier A approved, pinned in `bench/downloads.toml`, downloaded and verified (102 files, 13.88 GB; `oculyx-bench verify`: 102 ok). Tier B and the "not resolved" items are still awaiting approval.**

Originally written before approval; the text below is unchanged apart from this status. Sizes, licences and checksums for Hugging Face items were read
from the Hugging Face API on 2026-11-03 (`/api/models/<id>?blobs=true`). On approval each file is
pinned in `bench/downloads.toml` by **commit revision** (not `main`), with its full sha256 from the
LFS metadata, and fetched with `oculyx-bench fetch --yes`, which verifies size and sha256. Everything
lands in `data/` (gitignored). Budget cap from the owner: 30 GB.

## Tier A: needed for bake-offs B0 and B1 (about 13.9 GB)

| Item | Repo | File | Size | Licence | Used for |
|---|---|---|---|---|---|
| Qwen3-VL-2B GGUF | `Qwen/Qwen3-VL-2B-Instruct-GGUF` | `Qwen3VL-2B-Instruct-Q4_K_M.gguf` | 1107 MB | Apache-2.0 | B1 VLM, llama.cpp |
| | | `mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf` | 445 MB | | |
| Qwen3-VL-4B GGUF | `Qwen/Qwen3-VL-4B-Instruct-GGUF` | `Qwen3VL-4B-Instruct-Q4_K_M.gguf` | 2497 MB | Apache-2.0 | B1 VLM |
| | | `mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf` | 454 MB | | |
| Gemma 4 E2B GGUF | `ggml-org/gemma-4-E2B-it-GGUF` | `gemma-4-E2B-it-Q4_0.gguf` | 2842 MB | Apache-2.0 | B1 VLM |
| | | `mmproj-gemma-4-E2B-it-Q8_0.gguf` | 557 MB | | |
| SmolVLM2-2.2B GGUF | `ggml-org/SmolVLM2-2.2B-Instruct-GGUF` | `SmolVLM2-2.2B-Instruct-Q4_K_M.gguf` | 1113 MB | Apache-2.0 | B1 VLM |
| | | `mmproj-SmolVLM2-2.2B-Instruct-Q8_0.gguf` | 593 MB | | |
| Qwen3-VL-2B weights (safetensors) | `Qwen/Qwen3-VL-2B-Instruct` | `model.safetensors` + tokenizer/config files | 4255 MB | Apache-2.0 | B0 option A: Transformers + pruning, the only path where the existing pruning code runs |
| OmniFall labels and splits | `simplexsigil2/omnifall` (dataset) | `labels/*.csv`, `splits/**`, `parquet/**` | about 20 MB | **CC-BY-NC-4.0** (evaluation only, never redistributed) | B4 fall evaluation metadata |

## Tier B: only if Tier A results justify them (each needs a separate OK)

| Item | Size | Licence | Why it might be needed |
|---|---|---|---|
| Gemma 4 E4B GGUF Q4_0 + mmproj Q8_0 (`ggml-org`) | 4591 + 560 MB | Apache-2.0 | `gpu-large` tier; will not fit beside the perceive stack on 6 GB |
| Qwen3-VL-4B safetensors | 4967 + 3909 MB | Apache-2.0 | B0 option A at 4B |
| Qwen3.5-2B safetensors (`Qwen/Qwen3.5-2B`) | 4548 MB | Apache-2.0 | no official GGUF exists on the Qwen or ggml-org pages (HTTP 401 on `Qwen/Qwen3.5-4B-GGUF`, `ggml-org/Qwen3.5-*-GGUF`), so it would be converted locally with llama.cpp's script |
| OmniFall synthetic set (`data_files/omnifall-synthetic_av1.tar`) | 9717 MB | CC-BY-NC-4.0 | extra fall variety; synthetic, so weak evidence for real cameras |

Tier A plus every Tier B item would be about 42 GB, over the 30 GB cap, so Tier B is chosen after Tier A.

## Not resolved: need your decision or more verification before I can list them

| Item | Problem |
|---|---|
| **RF-DETR Nano/Small/Medium weights** | Code is Apache-2.0 (PyPI `rfdetr` 1.11.2, 2026-10-04). Its package downloads COCO weights from a Roboflow-controlled host I have not verified, and that host is not on your allowlist (Hugging Face, official dataset pages, Frigate releases). Approve adding it after I confirm the URL and checksum, or tell me where to get them. |
| **Frigate 0.18.2** (released 2026-10-15) | Distributed as a container image on `ghcr.io/blakeblackshear/frigate`, which is not on the allowlist and whose size I could not read from the releases API (no release assets). Needs your OK for `docker pull` and the image size, which I will read from the registry first. |
| **llama.cpp binary** | Latest release tag reported by GitHub is `v0.8.0` (2026-10-28), but the API returned no Windows assets in my query. I will resolve the exact CUDA build name, size and digest before asking. |
| **D-Fire** | Official repo `gaiasd/DFireDataset`. I have not confirmed where the images are hosted or their size, and the licence (CC0) is from a secondary source. |
| **Le2i, UR Fall, CAUCAFall** (fall videos) | Hosted by their authors' institutions. Hosts, sizes and licences not yet verified; OmniFall's repo does not contain these videos. |
| **UCF-Crime, ShanghaiTech, Avenue** | Not planned for download: very large or unverified. Avenue is the only one likely to fit the cap. |

## What I need from you

Approve Tier A as listed (or edit it), say which "Not resolved" hosts I may add to the allowlist,
and confirm Docker may pull the Frigate image.
