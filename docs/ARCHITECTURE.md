# Architecture

What runs today comes first. Sections marked *planned* are designs, not features; reasons are in
[DECISIONS.md](DECISIONS.md).

## What runs today (**built**)

```mermaid
flowchart LR
    SRC[file / webcam / RTSP] --> DET[RF-DETR Nano<br/>10 fps] --> TRK[IoU tracker]
    TRK --> RULE[box fall rule]
    TRK --> SCENE[scene monitor<br/>people, posture, outcome]
    RULE -->|candidate| SCENE
    SCENE -->|timeline + pending incident| DB[(SQLite)]
    SCENE -->|clip| W[evidence thread<br/>keyframe, clip, Qwen3-VL]
    W -->|verdict + description| DB
    DB --> ASK[oculyx ask]
    DB --> API[FastAPI<br/>oculyx serve] --> UI[React dashboard]
    SCENE -.->|latest frame, in memory only| API
```

One process. Monitoring and evidence each have a thread; `oculyx serve` adds the web server, and
starts and stops the monitoring thread on request. Each incident carries three independent answers:

| Question | Values | Decided by |
|---|---|---|
| Is the person up? | upright / low / unknown | box shape, held for 0.5-1 s |
| What became of them? | down, recovered, lost | scene monitor |
| Was it a fall? | pending, confirmed, rejected, unconfirmed | the VLM; `unconfirmed` whenever it is off, fails or is unclear |

The three-process design below is the plan for V2, not what runs now.

## Process model (D-015, *planned*)

```mermaid
flowchart LR
    subgraph P1[perceive process]
        CAMS[cameras] --> DT[detect + track + rules]
        DT --> CLIPS[(clips and keyframes on disk)]
    end
    subgraph P2[reasoner process - GPU]
        SRV[OpenAI-compatible API<br/>llama-server / Ollama / research server]
    end
    subgraph P3[api process]
        API[FastAPI + SSE] --> TX[alert transports]
    end
    DB[(SQLite WAL<br/>event state machine)]
    DT -->|candidate + clip path| DB
    DB -->|next candidate| SRV
    SRV -->|assessment| DB
    DB --> API
    TX -->|delivery result| DB
```

- Frames never cross a process boundary; only event IDs and file paths do.
- Event states: `candidate -> assessing -> confirmed | rejected | unconfirmed -> alerted`. After a crash
  or restart, work resumes from the stored state, so an alert is neither lost nor sent twice.
- The reasoner can be killed and restarted without touching cameras. If it is down or exceeds its
  deadline, a high-confidence candidate is alerted as `unconfirmed`.
- MQTT is an output (Home Assistant discovery and events), not the internal bus.

## Research stack vs runtime stack (D-014, *planned*)

| | Research and evaluation | Shipped runtime |
|---|---|---|
| Detector, pose | PyTorch (RF-DETR, rtmlib) | ONNX on onnxruntime-gpu; TensorRT per tier |
| VLM | Transformers, with pruning hooks | llama.cpp `llama-server` or Ollama |
| Install | `uv sync --group ml` (several GB) | no PyTorch |

Pruning has two levels: frame and region selection before encoding (any runtime), and token-level
temporal pruning inside the encoder (research, or an upstream llama.cpp contribution).

## Safe by default (**built**)

- API binds to `127.0.0.1`. Any other bind address is rejected at config load unless an
  `access_token` of at least 24 characters is set (`oculyx.core.config`).
- No telemetry setting exists, because there is no telemetry code.
- No identity features: no face recognition, no re-identification.

## Hardware tiers (**built**: detection; capabilities unmeasured)

`oculyx doctor` reads CPU, RAM and NVIDIA GPUs, detects Jetson and Apple Silicon, and **creates a
real ONNX Runtime session per execution provider** to check it works. A provider that is listed but
silently falls back to CPU is reported as unusable. Thresholds are hypotheses:

| Tier | Rule | Measured capability |
|---|---|---|
| `cpu` | no NVIDIA GPU, or under 4 GB VRAM | none yet |
| `gpu-small` | 4 GB to under 10 GB (design target: 6 GB laptop GPU) | none yet |
| `gpu-large` | 10 GB and up | none yet |
| `jetson` | device-tree model says Jetson | none; not claimed in v1 |
| `apple-silicon` | Darwin on arm64 | none; not claimed in v1 |

## Evaluation harness (**built**)

```mermaid
flowchart LR
    S[suite dir<br/>clips + label JSON] --> R[runner]
    SYS[system under test] --> R
    R --> M[match + metrics]
    M --> J[results JSON<br/>with hardware + git sha]
    J --> G{gate vs<br/>committed baseline}
    G -->|pass| OK[CI green]
    G -->|fail| FAIL[CI red]
```

A system is anything that turns a clip into timed alerts. The same harness will score the Frigate
baseline and every Oculyx configuration, so ablations (pruning on/off, VLM confirmation on/off,
detector A vs B, hardware tier) differ only in the system under test.

## Repository layout

```
packages/
  oculyx-core/    config, hardware detection, tiering, CLI            (built)
  oculyx-bench/   labels, metrics, runner, gate, downloader, synthetic  (built)
  oculyx-perceive/ frame source, detector and tracker adapters, rules, pipeline (in progress)
  oculyx-reason/   prompts, research reasoner (Qwen3-VL via Transformers), confirmation system
  oculyx-events/   people, posture and incident state machines           (built)
  oculyx-memory/   SQLite event store, question answering                (built)
  oculyx-api/      HTTP API: access control, incidents, review, questions (built)
  oculyx-app/      the `oculyx` command, monitoring loop and service     (built)
apps/dashboard/   React + TypeScript page, built into oculyx-api         (built)
bench/            baselines, records (source of BENCHMARKS.md tables), download manifest
docs/             living documents
tools/labeller/   offline labelling page
tools/check_repo.py  hygiene check (CI and optional pre-commit hook)
experiments/      one-off research scripts whose results become records
```

Packages are added when they have code, not before.
