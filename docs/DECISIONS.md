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
**Decided.** No face recognition or re-identification. Reasons: privacy,
the owner's requirement, and model-licence risk (InsightFace weights; unverified).

## D-004 In-process bus, MQTT as an output
**Superseded by D-015 (2026-12-16).** Original text kept for the record.
**Decided, revisit if multi-node.** On one machine an asyncio bus with a SQLite outbox is simpler
and fails less. MQTT is an alert transport and Home Assistant discovery output. NATS dropped.

## D-005 Network exposure is opt-in and authenticated
**Decided and built.** Default bind `127.0.0.1`; any other host requires a token of at least 24
characters, enforced by `OculyxConfig` at load time (tests: `test_config.py`). Motivation: an
unauthenticated camera API on a home network hands the live view to every guest and IoT device.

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
**Decided framing.** An earlier experiment by the author, not in this repository: 39.88% visual-token reduction (39,100 to 23,505 tokens),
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
`bench/downloads.toml`.

## D-011 Downloads are pinned by revision and verified by content hash
**Built, used 2026-11-03.** `oculyx-bench pin-hf` reads size and checksum from the Hugging Face API
(metadata only), pins each URL to the repo commit instead of `main`, and refuses to pin if the repo's
declared licence differs from the one the caller expects. Large files are verified by sha256 (from LFS
metadata); small files, which have no sha256 published, by their git blob sha1, which hashes the
content. `oculyx-bench fetch --yes` discards any file whose size or hash differs. Tier A (102 files,
13.88 GB) downloaded and re-verified: `oculyx-bench verify` reports 102 ok, 0 corrupt.

## D-012 VLM calls must run under a hard VRAM cap
**Built into the B0 script, to be built into P3; evidence 2026-11-03.** Uncapped, Qwen3-VL-2B bf16 at
3584 visual tokens ran with a reported 7017 MB peak on a 6141 MB RTX 4050 and took 44 s to prefill,
against 1.5 s at half the tokens, because the Windows driver spilled to system RAM instead of raising
an out-of-memory error. The allocator is therefore capped (`set_per_process_memory_fraction(0.95)`) so
an oversized request fails fast and the reasoner can fall back to fewer frames or an unconfirmed alert.

## D-013 B0 part 1 changes where pruning is expected to pay off
**Finding, not yet a decision.** On the 6 GB card a 4-frame 640x360 clip costs 0.26 s to prefill, so for
short event clips decoding the answer dominates latency. Token pruning is expected to matter for longer
clips and higher resolution (about 1800 visual tokens is the bf16 ceiling here), where it lets the same
card read more footage. This weakens the "pruning makes alerts faster" story and strengthens the
"pruning lets a small GPU see more" story. **Pending:** B2 on real clips, which needs the owner's
recordings, and B0 part 2 (llama.cpp), which needs the llama.cpp binary download approved.

## D-014 Research stack and runtime stack are separate
**Decided (owner, 2026-12-16).** PyTorch and Transformers are for research and evaluation only (the
`ml` dependency group): pruning hooks, ablations and measurement are easy there. The shipped runtime
does not depend on PyTorch:
- detector and pose models run as ONNX on onnxruntime-gpu (TensorRT as an option per tier);
- the VLM is served by llama.cpp (`llama-server`, or Ollama's bundled copy) behind an
  OpenAI-compatible API.

Evidence: a CUDA PyTorch install is several GB and failed on the dev machine with an access error in
the package cache; onnxruntime's CUDA provider only loaded after `import torch` (D-007), a coupling
the product must not have. Consequence for pruning: it is built in two levels. (1) Runtime-agnostic
*frame and region selection* before encoding, which works with any server unchanged. (2) Token-level
temporal pruning inside the vision encoder, kept as a research result or contributed upstream to
llama.cpp, never maintained as a private fork: a third-party llama.cpp pruning patch stopped applying
after an upstream multimodal refactor in November 2026
([repo](https://github.com/waleedabujaish/llama.cpp-visual-token-pruning)). Required baseline: Gemma 4's
built-in per-image visual-token budget (70 to 1,120 tokens). **Pending:** ONNX export and parity test
of the chosen detector; llama.cpp serving measured against the B0 Transformers numbers.

## D-015 Three processes, SQLite as the shared state (supersedes D-004)
**Decided (owner, 2026-12-16).** One process for everything lets a VLM out-of-memory error or hang
take down perception, and the VLM's CPU-side preprocessing competes with the camera loop for the GIL.
- `perceive`: cameras, detector, tracker, rules; writes clips and keyframes to disk.
- `reasoner`: one GPU process behind an OpenAI-compatible HTTP API; restartable on its own; runtime
  swappable (llama-server, Ollama, or the research Transformers server).
- `api`: FastAPI, event store, search, alert transports.

SQLite (WAL) is the durable source of truth. An event moves through
`candidate -> assessing -> confirmed | rejected | unconfirmed -> alerted`, so a restart resumes where it
stopped and an alert is never lost or sent twice. Frames never cross a process boundary; only IDs and
file paths do. No message broker: MQTT remains an output (Home Assistant discovery and events).
**Pending:** build in P4; failure tests (kill the reasoner mid-assessment, fill the disk).

## D-016 Fall detection uses pose; training data must be licensable for an Apache-2.0 product
**Decided (owner, 2026-12-16); pose backend revised the same day after a licence check.** The
box-geometry rule is the cheap first stage only; box shape cannot separate a fall from sitting down
fast or bending.

Pose backend: **RTMPose via `rtmlib` is not used.** The library is Apache-2.0, but its default
weights are trained on "Body7", which includes MPII (no commercial use) and other sets whose terms
are disputed; requests to the maintainers for a ruling are unanswered
([mmpose #3275](https://github.com/open-mmlab/mmpose/issues/3275),
[#3279](https://github.com/open-mmlab/mmpose/issues/3279), checked 2026-12-16). Candidates in order:
1. RF-DETR keypoint model (listed as Apache-2.0, preview), same dependency as the detector;
2. MediaPipe pose (Apache-2.0; single-person, which limits multi-person rooms);
3. Ultralytics YOLO26-pose only as the optional AGPL extra, never the default.

Training-data rule: OmniFall labels are CC-BY-NC-4.0, so they are used to *evaluate* only. Any model
Oculyx ships is trained only on data whose licence allows it (GMDCSA24 is CC-BY-4.0; the owner's
consented recordings). **Pending:** confirm the RF-DETR keypoint weights' terms, then the pose bake-off
(B4) against the box rule on GMDCSA24, reported on the held-out subject.

## D-017 Engineering process for the long term
**Decided (owner, 2026-12-16), built where marked.**
- Benchmark tables are generated from committed records (`bench/records/`); CI fails on drift. **Built.**
- `tools/check_repo.py` in CI and as an optional pre-commit hook: no data, media, weights, NUL bytes or
  secrets. **Built.** Code is written as files, never through shell heredocs (cause of an earlier NUL
  byte and two broken string literals).
- Downloads resume interrupted `.part` files with HTTP Range and still verify the whole-file checksum. **Built.**
- Precision and recall carry 95% Wilson intervals, because event counts are small. **Built.**
- Real-clip results use cross-subject splits fixed before looking at results (GMDCSA24: tune on
  subjects 1-3, report on subject 4, matching OmniFall's split).
- Evaluation caches detector and VLM outputs so rule changes do not re-run models.
- One uv environment; on this Windows machine uv's cache lives at `C:\uvcache` because the default
  cache path failed with an access error during the PyTorch install.
- Planned: 24-hour soak test, camera-disconnect and reasoner-crash tests, a single model registry that
  generates LICENSES.md and the download manifest, Dependabot for packages and Actions, and a short
  monthly landscape review.

## D-018 First real-video result: what VLM confirmation does and does not buy (yet)
**Finding, 2026-12-16; see BENCHMARKS.md section 4.** On GMDCSA24 with a cross-subject split fixed in
advance, the box-geometry rule with RF-DETR Nano found 14 of 17 held-out falls with 5 false alerts.
Adding Qwen3-VL-2B confirmation (8 frames, prompt `fall-confirm-v1`) removed 1 of those 5, after
removing 4 of 8 on the development subjects, at a median 0.56 s per check. It said "yes" to three of
five deliberate lie-downs on a bed (corrected 2026-12-24 from "three of four"). With these counts the intervals overlap, so the project does **not**
claim that VLM confirmation improves fall alerts. Consequences:
1. The VLM's first job in the product is the *description* of an event, which it does well cheaply;
   *gating* alerts on its yes/no stays an option that has to earn its place on more data.
2. Next levers, in order of expected value: pose-based falls (D-016), more frames or a short temporal
   question ("was the lie-down controlled?"), a larger model on bigger GPUs, then token pruning to make
   longer clips affordable (D-013).
3. More held-out data is needed before any claim: the owner's recordings, and a second public set.
Also measured: cold-loading Qwen3-VL-2B (4.3 GB safetensors) through Transformers took about 10 minutes
on this laptop, another reason the runtime uses llama.cpp's memory-mapped GGUF files (D-014); not yet timed.

Correction (2026-12-24): the same load took 9.6 s with the file already in the disk cache, so the
10-minute figure is a worst case, not typical.

## D-019 First end-to-end version: one process, SQLite only, answers without a language model
**Built, 2026-12-24.** `oculyx run` and `oculyx ask`. Choices and their reasons:
- **Posture, outcome and verification are separate.** One list of states cannot say "lying down, and the
  fall is not confirmed yet". A person being down, getting up, and the event having been a real fall are
  different questions with different evidence.
- **Recovery needs height as well as shape:** upright for 1 s at 60% or more of the height before the fall,
  so sitting up on the floor does not count. Box shape still cannot tell a chair from standing, so the
  wording is "upright again".
- **Losing sight of someone is its own outcome.** The detector often loses people on the floor. Reporting
  that as "left" or "recovered" would be a false all-clear.
- **Incidents are stored before the VLM sees them,** and every failure ends in `unconfirmed`, never in
  silence. Rejected incidents are kept and disclosed in answers.
- **`ask` uses rules and SQL, not an LLM.** It understands fewer phrasings but cannot report an event that
  was never stored. It separates "no falls recorded" from "nothing was being watched".
- **No ChromaDB.** A home produces few events; SQLite FTS5 searches descriptions by stemmed words. Revisit
  if measured questions fail for lack of semantic matching.
- **One process, VLM on a thread,** instead of D-015's three processes, which remain the V2 plan.

## D-020 One product, nothing kept "for later" in the code
**Decided (owner, 2026-12-24).** Removed: alert, transport and generic event-store interfaces, fire, smoke
and intrusion event kinds, and the `encrypt_at_rest` setting, which had no effect and so was misleading.
None had an implementation. The day-by-day V1 plan and the download plan were superseded and are in Git
history. The synthetic suite still draws fire and intrusion: it tests the harness, not the product.

## D-021 Dashboard: FastAPI plus a static React page, polled, in one process
**Built, 2026-12-24.** `oculyx serve`. Choices and their reasons:
- **The page is served by the API itself.** One address and one login, and no cross-origin rules to get
  wrong. The page loads nothing from the internet, and the content security policy enforces that.
- **Loopback is not trusted blindly.** Any website open in the same browser can send requests to
  `127.0.0.1`. The API therefore checks the `Host` header (DNS rebinding) and requires a custom header on
  every request that changes something (cross-site requests).
- **Off loopback, a token is exchanged for a cookie** that scripts cannot read. Attempts are limited to 5 a
  minute. There is no TLS: put a reverse proxy in front before using it beyond a trusted network.
- **Polling, not WebSockets.** One or two viewers at home; polling reconnects by itself. Revisit if measured
  delay matters.
- **Live frames are never written to disk.** They are drawn only when someone is looking.
- **Clips are WebM (VP8).** The OpenCV build here cannot write H.264, and browsers do not play its `mp4v`.
- **A person's review outranks the model.** Marking an incident as real or a false alarm changes the answers.
  The model's verdict is kept, so its error rate on real use can be measured later.

## D-022 Fix the fall rule before replacing it with a pose model
**Decided and built, 2026-12-24.** Tracing the 8 falls the box rule missed showed that most were failures of
memory, not of box geometry: no upright view beforehand, a track broken mid-fall, or a person the detector
stopped seeing. Three small additions to the rule recover 6 of them at no extra model cost (BENCHMARKS.md
section 6). A pose model would not have helped where the detector lost the person, and its weights' licence is
unresolved (D-016). Revisit pose if unseen clips show misses that box shape cannot separate.
