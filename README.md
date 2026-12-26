<div align="center">

<img src="apps/dashboard/public/icon.svg" width="88" height="88" alt="">

# Oculyx

**A private fall monitor that runs on your own computer.**

It watches a camera, notices when somebody seems to fall, takes a second look with a vision-language model,
raises the alarm and answers questions about what happened. No cloud, no subscription, no telemetry.

[![CI](https://github.com/satyamshrivastav955-dotcom/oculyx/actions/workflows/ci.yml/badge.svg)](https://github.com/satyamshrivastav955-dotcom/oculyx/actions/workflows/ci.yml)
[![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache_2.0-20242a)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-20242a?logo=python&logoColor=white)](pyproject.toml)
[![PyTorch](https://img.shields.io/badge/PyTorch-20242a?logo=pytorch&logoColor=white)](docs/ARCHITECTURE.md)
[![React and TypeScript](https://img.shields.io/badge/React_+_TypeScript-20242a?logo=react&logoColor=white)](apps/dashboard)

[![Try the demo](https://img.shields.io/badge/Try_the_demo-ffbf1f?style=for-the-badge)](https://satyamshrivastav955-dotcom.github.io/oculyx/)

[Features](#features) · [Results](#results) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Documentation](#documentation)

<a href="https://satyamshrivastav955-dotcom.github.io/oculyx/"><img src="docs/images/dashboard.webp" width="100%" alt="Somebody walks through a room and falls. Oculyx marks them as down, and a red band across the page says that somebody fell."></a>

<sub>Real output, not a mock-up. An acted clip from <a href="https://doi.org/10.5281/zenodo.12921216">GMDCSA24</a> (CC BY 4.0); the person was blurred before Oculyx saw it, and the last picture is held.</sub>

</div>

> [!WARNING]
> **Do not rely on Oculyx for anyone's safety.** In its latest test on new people it missed more than half of the falls, and it
> raises false alarms. So far it has only been measured on short, acted clips. It is not a medical device.

## Features

| What it does | How |
|---|---|
| **Watches in real time** | A webcam, a network camera or a video, ten pictures a second, on a laptop graphics card with 6 GB |
| **Looks twice** | Each possible fall is checked by Qwen3-VL-2B. Only a clear "no" silences an alarm; doubt never does |
| **Follows it to the end** | Possible fall, still down, upright again, or lost from view |
| **Raises the alarm** | On the page and, if you like, on your phone, with reminders until somebody responds |
| **Answers questions** | "Did anyone fall near the bed last night?", from stored facts, with the clip as evidence |
| **Admits when it cannot see** | No picture, too dark, too slow, model missing, battery low, disk full |
| **Keeps little** | A picture and a clip of a few seconds per incident, for 30 days. It does not recognise who somebody is |

<table>
<tr>
<td width="68%"><img src="docs/images/incident.webp" alt="An incident: its clip, what happened before and after, how sure the vision model was, and the buttons Real fall and False alarm"></td>
<td width="32%"><img src="docs/images/phone.webp" alt="The alarm at the size of a phone"></td>
</tr>
<tr>
<td align="center"><sub>Every incident keeps its clip, its timeline and the model's verdict, which you can overrule</sub></td>
<td align="center"><sub>The same page on a phone</sub></td>
</tr>
</table>

## Results

| Test | Falls found | Other clips with a false alarm |
|---|:---:|:---:|
| **Unseen: new people, steep surveillance cameras** (HARE) | **123 of 266 (46%)** | **18 of 950 (2%)** |
| Unseen: ten new people in a new room (CAUCAFall) | 29 of 50 (58%) | 1 of 50 |
| The same clips, after repairing what that test showed | 38 of 50 (76%) | 1 of 50 |
| Three people it was developed on (GMDCSA24) | 59 of 61 (97%) | 5 alarms in 123 clips |

**The first row is the honest one.** Its rules were written down before it ran, and it ran once. It shows the limit of the approach: a
rule that only sees the outline of a person cannot recognise a fall from steeply above, nor a slow one.

| On an RTX 4050 laptop | Measured |
|---|---|
| From the start of a fall until the message is sent | about 4 seconds |
| Speed | 10 pictures a second, each done in about 45 ms; 9 while it checks a fall |
| Checking one possible fall | about 1 second |
| Memory | 3.5 of 6 GB on the graphics card, 2.1 GB of system memory |

**The second look earns its place, at a price.** In the latest test it silenced 73 of the rule's 91 false alarms, and 13 of 136 real
falls with them.

**Better, but not the default yet.** Judging [the posture of the body](BENCHMARKS.md#the-posture-of-the-body-beside-the-outline) as
well finds 156 instead of 110 of 230 falls, with a false alarm in 23 instead of 18 of 721 other clips. The people were new to it,
the rooms were not.

[BENCHMARKS.md](BENCHMARKS.md) says how everything was measured, what else was tried, and what these numbers do *not* show.

## How it works

```mermaid
flowchart LR
    CAM([Camera]) --> DET

    subgraph PC["Your computer"]
        direction LR
        DET["<b>Find people</b><br/>RF-DETR Nano"] --> RULE["<b>Notice a fall</b><br/>tracker and rule"]
        RULE -->|possible fall| DB[("<b>Remember</b><br/>SQLite")]
        RULE -->|a few seconds| VLM["<b>Look twice</b><br/>Qwen3-VL-2B, 4-bit"]
        VLM -->|verdict, description| DB
        DB --> API["<b>Serve</b><br/>FastAPI"]
    end

    API --> UI([Page in the browser])
    DB --> PUSH([Alert on a phone])

    classDef step fill:#20242a,stroke:#8b949e,color:#ffffff
    classDef model fill:#ffbf1f,stroke:#ffbf1f,color:#1b1503
    class RULE,DB,API step
    class DET,VLM model
    style PC fill:transparent,stroke:#8b949e
```

A small network and a simple rule look at every picture. A large model looks only at the few seconds around a possible fall: it says
how sure it is and dismisses what is clearly none. That is how both fit into 6 GB.

What the design insists on:

- **A failure may delay an alarm, but not lose a fall.** Every incident is stored before it is judged, and alerts are sent from an
  [outbox](docs/DECISIONS.md#d-028-alerts-are-an-outbox) until they arrive.
- **Tests are fixed before they run.** The test on unseen people ran once, on rules and a program that were committed beforehand.
- **Every number has a record.** CI fails if a table in the benchmarks and its [record](bench/records) differ.
- **Closed by default.** It listens on this computer only. Any other address
  [needs a token](docs/DECISIONS.md#d-005-the-network-is-opt-in), and the page loads nothing from the internet.

More in the [architecture](docs/ARCHITECTURE.md) and the [decisions](docs/DECISIONS.md), with what was given up for each.

## Quick start

**You need** an NVIDIA graphics card with 6 GB, [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Node.js](https://nodejs.org) 22 or newer and about 15 GB of disk space.

```bash
# 1. Get the code and its libraries (several GB)
git clone https://github.com/satyamshrivastav955-dotcom/oculyx
cd oculyx
uv sync --group ml

# 2. Fetch both models (4.7 GB, checksums verified) and build the page
uv run oculyx-bench fetch rfdetr/nano Qwen/Qwen3-VL-2B-Instruct/ --yes
cd apps/dashboard
npm ci
npm run build
cd ../..

# 3. Check that nothing is missing, then start
uv run oculyx doctor
uv run oculyx serve
```

Open <http://127.0.0.1:8780> and choose a webcam, a network camera or a video. It also works without the page:

```bash
uv run oculyx run --source kitchen.mp4
uv run oculyx ask "what happened before the person fell?"
```

The [user guide](docs/USER_GUIDE.md) covers placing the camera, phone alerts, all settings, Docker and problems.

## Documentation

| Use it | Understand it | Trust it | Measure it yourself |
|---|---|---|---|
| [User guide](docs/USER_GUIDE.md) | [Architecture](docs/ARCHITECTURE.md) | [Benchmarks](BENCHMARKS.md) | [Recording protocol](docs/RECORDING_PROTOCOL.md) |
| [API](docs/API.md) | [Decisions](docs/DECISIONS.md) | [Privacy](docs/PRIVACY.md) | [Consent form](docs/CONSENT_FORM.md) |
| [Legal notes](docs/LEGAL.md) | [Questions about the design](docs/DESIGN_QUESTIONS.md) | [Threat model](docs/THREAT_MODEL.md) | [Label format](docs/LABEL_FORMAT.md) |

What is done and what could come next is in the [roadmap](docs/ROADMAP.md).

## Development

```bash
uv sync                                    # without the AI software; enough for all tests
uv run pytest
uv run ruff check .
uv run mypy
uv run oculyx-bench run                    # synthetic clips: tests the benchmark itself
uv run oculyx-bench report --check         # every table in BENCHMARKS.md matches its record

cd apps/dashboard
npm ci
npm run dev                                # the page with live reload; needs `oculyx serve` running
npm run dev -- --mode demo                 # the online demo, which needs no server
```

| Part | Built with |
|---|---|
| Seeing and judging | PyTorch, RF-DETR, Qwen3-VL with Transformers and bitsandbytes, OpenCV |
| Server and storage | Python 3.12, FastAPI, Pydantic, SQLite |
| Page | React, TypeScript, Tailwind CSS, Vite |
| Checks | pytest, mypy in strict mode, Ruff, GitHub Actions on Linux and Windows |

The code is a workspace with one package per stage of the pipeline:
[the packages, and what each may use](docs/ARCHITECTURE.md#the-packages-and-what-each-may-use). CI runs lint, types, tests, a
benchmark check and a security audit on Linux and Windows, and tests the page and the container image on Linux.

## Where it comes from

Oculyx brings together three earlier projects of mine. Their ideas were measured again, and only what helped with falls stayed.

| Earlier project | What stayed | What did not, and why |
|---|---|---|
| **ai-surveillance** | Noticing falls, clips around an incident, alerts on a phone | Face recognition, for privacy; detectors for fire, fights and smoking, to do one thing properly |
| **argus-vlm-optimization** | Showing the large model only what matters | Token pruning and a compressed cache: they pay off on long videos, not on sixteen pictures |
| **foveal-vlm** | A 4-bit model on 6 GB, questions about a time | Blurring all but the person: [it did not help](docs/DECISIONS.md#what-turned-out-differently) |

## Licence

[Apache 2.0](LICENSE), as are both models. [LICENSES.md](LICENSES.md) lists all models, datasets and packages.
