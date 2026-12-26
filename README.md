# Oculyx

[![CI](https://github.com/satyamshrivastav955-dotcom/oculyx/actions/workflows/ci.yml/badge.svg)](https://github.com/satyamshrivastav955-dotcom/oculyx/actions/workflows/ci.yml)

**A private fall monitor that runs on your own computer.** It watches a camera, notices when somebody seems to fall, checks
the moment with a vision-language model, alerts you, and answers questions about what happened. No cloud, no subscription, no
telemetry.

**[Try the demo in your browser](https://satyamshrivastav955-dotcom.github.io/oculyx/)**: a real run, recorded, nothing to install.

[![The dashboard: somebody walks through a room and falls. Oculyx marks them as down, and a red band says that somebody fell](docs/images/dashboard.webp)](https://satyamshrivastav955-dotcom.github.io/oculyx/)

*Real output, not a mock-up. The clip is from [GMDCSA24](https://doi.org/10.5281/zenodo.12921216) (CC BY 4.0), acted. The person
was blurred before Oculyx saw the video, and the last picture is held.*

> **Do not rely on it for anyone's safety.** In its latest test on new people it missed more than half of the falls, and
> it raises false alarms. So far it has only been measured on short, acted clips. It is not a medical device.

## What it does

- **Watches** a webcam, a network camera or a recorded video, ten pictures a second, on a laptop graphics card with 6 GB.
- **Follows an incident to its end:** possible fall, still down, upright again, or lost from view.
- **Checks each possible fall** with Qwen3-VL-2B. Only a clear "no" silences an alarm; doubt never does.
- **Alerts you** on the dashboard and, if you like, on your phone, and reminds you until somebody responds.
- **Answers questions** such as "did anyone fall near the bed last night?" from stored facts, with the clip as evidence.
- **Says when it cannot see:** no picture, too dark, too slow, model missing, battery low, disk full.
- **Keeps little:** a picture and a clip of a few seconds per incident, for 30 days. It does not recognise who somebody is.

## How well it works

| | |
|---|---|
| **Latest test: new people, steep surveillance cameras, unseen** | **123 of 266 falls found (46%); a false alarm in 18 of 950 other clips (2%)** |
| The test before: ten new people in a new room, unseen | 29 of 50 falls found; 1 false alarm in 50 everyday clips |
| Its clips after repairing what that test showed | 38 of 50 falls found; still 1 false alarm |
| Three people it was developed on | 59 of 61 falls found; 5 false alarms in 123 clips |
| From the start of a fall until the message is sent | about 4 seconds; 5 in the slowest of 12 falls |
| Speed | 10 pictures a second, each done in about 45 ms |
| Checking one possible fall | about 1 second |
| Memory | 3.5 of 6 GB on the graphics card, 2.1 GB of system memory |

**The first row is the honest one.** Its rules were written down before it ran, once. It shows the limit of the approach: a rule that
only sees the outline of a person cannot recognise a fall from steeply above, nor a slow one. In many of these clips the video
also ends right after the fall.

**Better, but not the default yet:** judging [the posture of the body](BENCHMARKS.md#the-posture-of-the-body-beside-the-outline) as
well finds 156 instead of 110 of 230 falls, with a false alarm in 23 instead of 18 of 721 other clips. The people were new to it, the
rooms were not. How everything was measured, what else was tried, and what the numbers do *not* show:
**[BENCHMARKS.md](BENCHMARKS.md)**.

## How it works

```mermaid
flowchart LR
    CAM[camera] --> DET[RF-DETR Nano<br/>finds people]
    DET --> RULE[tracker and fall rule<br/>every picture]
    RULE -->|possible fall| DB[(SQLite)]
    RULE -->|a few seconds| VLM[Qwen3-VL-2B<br/>was it a fall?]
    VLM -->|score, sentence| DB
    DB --> ALERT[alerts]
    DB --> UI[dashboard]
    DB --> ASK[questions]
```

A small network and a simple rule look at every picture. A large model looks only at the few seconds around a
possible fall: it says how sure it is and dismisses what is clearly none. Every incident is stored before it is judged, so a
failure can delay an alarm but not make a fall disappear. More in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Try it

You need an NVIDIA graphics card with 6 GB, [uv](https://docs.astral.sh/uv/getting-started/installation/),
[Node.js](https://nodejs.org) 22 or newer and about 15 GB of disk space.

```bash
git clone https://github.com/satyamshrivastav955-dotcom/oculyx && cd oculyx
uv sync --group ml                                                       # PyTorch and libraries, several GB
uv run oculyx-bench fetch rfdetr/nano Qwen/Qwen3-VL-2B-Instruct/ --yes   # both models, 4.7 GB, checksums verified
cd apps/dashboard && npm ci && npm run build && cd ../..
uv run oculyx doctor                                                     # says if anything is missing
uv run oculyx serve                                                      # then open http://127.0.0.1:8780
```

Choose a webcam, a network camera or a video on the page. Without the page:

```bash
uv run oculyx run --source kitchen.mp4
uv run oculyx ask "what happened before the person fell?"
```

The [user guide](docs/USER_GUIDE.md) covers placing the camera, phone alerts, all settings, Docker and problems.

## Documents

| | |
|---|---|
| [User guide](docs/USER_GUIDE.md) | install, place the camera, alerts, settings |
| [Architecture](docs/ARCHITECTURE.md) | data flow, state machines, database, failures |
| [Benchmarks](BENCHMARKS.md) | method, results, experiments, limits |
| [Questions about the design](docs/DESIGN_QUESTIONS.md) | why RF-DETR, why two stages, why no foveation, how it fits into 6 GB |
| [Decisions](docs/DECISIONS.md) | what was chosen, on what evidence, and what was given up |
| [API](docs/API.md) | generated from the code |
| [Privacy](docs/PRIVACY.md), [threat model](docs/THREAT_MODEL.md), [legal notes](docs/LEGAL.md) | what is stored, who could get at it, what the law may ask |
| [Roadmap](docs/ROADMAP.md) | what is missing |
| [Recording protocol](docs/RECORDING_PROTOCOL.md), [consent form](docs/CONSENT_FORM.md), [label format](docs/LABEL_FORMAT.md) | for measuring with your own clips |

## Develop

```bash
uv sync                                    # without the AI software; enough for all tests
uv run pytest
uv run ruff check . && uv run mypy
uv run oculyx-bench run                    # synthetic clips: tests the benchmark itself
uv run oculyx-bench report --check         # every table in BENCHMARKS.md matches its record
cd apps/dashboard && npm ci && npm run dev # the page with live reload; needs `oculyx serve` running
npm run dev -- --mode demo                 # the online demo, which needs no server
```

Tested with Python 3.12, which uv installs by itself. Strict types on both sides, and one package per stage of the pipeline: see
[the packages](docs/ARCHITECTURE.md#the-packages-and-what-each-may-use). CI runs lint, types, tests, a benchmark check and a
security audit of all packages on Linux and Windows, and tests the dashboard and the container image on Linux.

## Licence

Apache-2.0 ([LICENSE](LICENSE)), as are the models. [LICENSES.md](LICENSES.md) lists all models, datasets and packages.
