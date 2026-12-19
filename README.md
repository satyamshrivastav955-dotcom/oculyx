# Oculyx

A private fall monitor that runs on your own computer. Oculyx watches a video, webcam or network
camera, notices when someone appears to fall, tracks whether they get back up, saves the evidence, and
answers questions about what happened. No cloud, no subscription, no telemetry.

> **Status: pre-alpha.** It works end to end, from a local dashboard or the command line. It has only been measured on short,
> staged clips (see [BENCHMARKS.md](BENCHMARKS.md)), it misses falls (5 of 61 on the clips it was developed on, probably more on new ones) and raises false alerts, and it
> sends no notifications. **Do not rely on it for anyone's safety.** It is not a medical device.

## What exists today

| Area | State |
|---|---|
| `oculyx run`: video file, webcam or RTSP camera, with reconnection | working; RTSP not tried with a real camera |
| Incidents: fall, still down, upright again, lost from view | working; recovery is not benchmarked (no public clips with one here) |
| Event store (SQLite) with keyframe, clip and retention limit | working, unit-tested |
| `oculyx ask`: questions answered from stored records only | working; understands a fixed set of question types |
| `oculyx serve`: dashboard with live view, incidents, clips, review and questions | working; tested in a browser on dataset clips |
| Hardware detection and tiering (`oculyx doctor`) | working, unit-tested |
| Safe config (loopback bind; token required for any network exposure) | working, unit-tested |
| Evaluation harness (event precision/recall, false alerts per camera-day, alert delay) | working, unit-tested |
| CI: lint, tests, benchmark regression gate on a synthetic smoke suite | passing on Ubuntu and Windows |
| Recording protocol, consent form, labelling tool | written; labeller tested in a browser, not with real recordings |
| Perception: RF-DETR detector, in-house tracker, box-based fall rule | working; first real-video results in BENCHMARKS.md |
| Reasoning: Qwen3-VL-2B checks and describes each candidate | working; benefit as a filter not established |
| Notifications, foveation, token pruning | not started |

## Use it

Needs an NVIDIA GPU (built for 6 GB), several GB for PyTorch, 4.7 GB of model files, and Node.js 22 or
newer to build the dashboard. Downloads are
pinned by revision and checked against known hashes.

```bash
uv sync --group ml
uv run oculyx-bench fetch rfdetr/nano Qwen/Qwen3-VL-2B-Instruct/ --yes

cd apps/dashboard && npm ci && npm run build && cd ../..   # once, and after updates
uv run oculyx serve                               # then open http://127.0.0.1:8780
```

Or without the dashboard:

```bash
uv run oculyx run --source path/to/video.mp4      # or --source 0 for the webcam; Ctrl+C stops
uv run oculyx run --source 0 --no-vlm             # lighter: falls are saved as unconfirmed
uv run oculyx ask "did anyone fall today?"
uv run oculyx ask "did the person get back up?"
uv run oculyx ask "what happened before the person fell?"
uv run oculyx ask "show me the incident around 00:12"
```

Incidents, a keyframe and a clip of a few seconds are stored unencrypted in `data/events/`. The full
video is never stored unless you pass `--annotate`. Sessions older than 30 days are deleted the next
time `oculyx run` or `oculyx serve` starts (`storage.retention_days`). Run one monitor at a time.

## Develop

```bash
uv sync
uv run oculyx doctor          # what machine is this, and which tier
uv run pytest                 # unit tests
npm run dev                   # in apps/dashboard: live-reloading page; needs `oculyx serve` running
uv run oculyx-bench run       # synthetic smoke suite (exercises the harness, proves nothing about accuracy)
uv run oculyx-bench report --check   # benchmark tables match their committed records
python tools/check_repo.py    # no data, media, weights, NUL bytes or secrets in git
```

Model and evaluation work needs the research stack (several GB; see D-014):

```bash
uv sync --group ml           # on Windows, set UV_CACHE_DIR to a short path such as C:\uvcache first
```

## Documents

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the three layers and how the pieces fit
- [docs/DECISIONS.md](docs/DECISIONS.md): why each major choice was made, with evidence
- [docs/ROADMAP.md](docs/ROADMAP.md): state and next steps
- [BENCHMARKS.md](BENCHMARKS.md): method, hardware, results
- [docs/RECORDING_PROTOCOL.md](docs/RECORDING_PROTOCOL.md), [docs/CONSENT_FORM.md](docs/CONSENT_FORM.md), [docs/LABEL_FORMAT.md](docs/LABEL_FORMAT.md)
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md), [docs/LEGAL.md](docs/LEGAL.md)
- [LICENSES.md](LICENSES.md): third-party models, datasets and code

## Licence

Apache-2.0 ([LICENSE](LICENSE)). The default install uses only permissively licensed models.
Ultralytics YOLO (AGPL-3.0) is supported as an optional extra and is never bundled.
