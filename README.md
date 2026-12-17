# Oculyx

Private, offline-capable video intelligence for homes and small sites. Oculyx detects events (falls,
intrusion, fire and smoke), explains them in plain language, remembers them so they can be searched,
and alerts people even when the internet is down. It runs on your own hardware: no cloud, no
subscription, no telemetry.

> **Status: pre-alpha (P1, foundations).** There is no working detector, VLM or app yet.
> What exists is the evaluation harness, hardware detection and the safe-by-default configuration.
> Nothing in this README is a performance claim; claims arrive only with a reproducible benchmark
> in [BENCHMARKS.md](BENCHMARKS.md).

## What exists today

| Area | State |
|---|---|
| Hardware detection and tiering (`oculyx doctor`) | working, unit-tested |
| Safe config (loopback bind; token required for any network exposure) | working, unit-tested |
| Evaluation harness (event precision/recall, false alerts per camera-day, alert delay) | working, unit-tested |
| CI: lint, tests, benchmark regression gate on a synthetic smoke suite | configured, not yet run on GitHub |
| Recording protocol, consent form, labelling tool | written; labeller tested in a browser, not with real recordings |
| Perception: RF-DETR detector, in-house tracker, box-based fall rule | working; first real-video results in BENCHMARKS.md |
| Reasoning: VLM confirmation of fall candidates (research path) | working; being measured |
| Token pruning in the live path, memory, alerts, app, site | not started |

## Try it

```bash
uv sync
uv run oculyx doctor          # what machine is this, and which tier
uv run pytest                 # unit tests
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
