# Architecture

Status: design plus the pieces marked **built**. Everything else is a hypothesis awaiting a bake-off
(see [DECISIONS.md](DECISIONS.md)).

## Three layers

```mermaid
flowchart LR
    CAM[Cameras<br/>RTSP / USB / file] --> ING[go2rtc + frame reader]
    ING --> PER

    subgraph PER[1. PERCEIVE - every frame, cheap]
        DET[detect] --> TRK[track] --> POSE[pose]
        POSE --> FALL[fall rules]
        DET --> FIRE[fire / smoke]
    end

    PER -->|event candidate + clip ring buffer| REA

    subgraph REA[2. REASON - only on candidates]
        PRUNE[temporal token pruning] --> VLM[small VLM<br/>describe + judge]
        VLM --> GATE[confirmation gate]
    end

    REA -->|confirmed event| MEM
    PER -->|high-confidence rule hit<br/>if VLM unavailable| MEM

    subgraph MEM[3. REMEMBER and ALERT]
        STORE[(SQLite WAL<br/>events + FTS5 + embeddings)]
        OUT[alert transports]
    end

    STORE --> API[FastAPI<br/>REST + SSE]
    OUT --> T1[ntfy / Telegram]
    OUT --> T2[MQTT + Home Assistant]
    OUT --> T3[Bitchat BLE]
    OUT --> T4[Meshtastic LoRa - text only]
    API --> APP[PWA]
```

The VLM never runs on every frame. It runs on a short clip around an event candidate.
If the VLM is unavailable (CPU tier, out of memory), high-confidence rule hits still alert, flagged
as unconfirmed.

## Process model

One Python process per concern, talking through an in-process asyncio bus on a single machine.
SQLite (WAL) is the durable outbox, so an alert that fails to send is retried after a restart.
MQTT is an *output* (alerts, Home Assistant discovery), not the internal bus. NATS is not used.
Reasons and numbers: [DECISIONS.md](DECISIONS.md) D-004.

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
| `jetson` | device-tree model says Jetson | none; no hardware available |
| `apple-silicon` | Darwin on arm64 | none; no hardware available |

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
  oculyx-perceive/ oculyx-reason/ oculyx-memory/ oculyx-alerts/ oculyx-api/   (added with their phase)
apps/web, apps/site                                                    (P5, P6)
bench/            baselines and download manifest
docs/             living documents
tools/labeller/   offline labelling page
```

Packages are added when they have code, not before.
