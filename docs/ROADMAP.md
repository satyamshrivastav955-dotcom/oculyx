# Roadmap

Last updated: 2026-11-03.

## State

| Phase | State |
|---|---|
| P0 Research and decisions | done, approved by owner 2026-11-03 |
| P1 Foundations | **built and committed locally (not pushed)**; owner review pending |
| P2 Perceive | not started |
| P3 Reason | not started |
| P4 Remember and Alert | not started |
| P5 App | not started |
| P6 Landing page and docs | not started |
| P7 Release | not started |
| P8 Interview pack | not started |

## P1 contents

- Workspace (`uv`), Apache-2.0, CI definition (lint, tests, benchmark gate on Ubuntu and Windows)
- `oculyx doctor`: hardware detection, ONNX provider probing, tier
- Safe config: loopback bind, token required for any network exposure
- Evaluation harness: label format, event metrics, runner, regression gate, synthetic suite
- Dataset tooling: download manifest with size, checksum and licence, host allowlist, `--yes` gate, `pin-hf` revision pinning
- Tier A downloaded to `data/` (13.88 GB, 102 files, all verified)
- Recording protocol, consent form, offline labelling page
- Threat model, legal note, licence register, download plan

## Not verified yet

- CI has not run on GitHub (nothing is pushed).
- The labelling page has been exercised only against its own export logic, not with real recordings.
- Tier B and the unresolved hosts (RF-DETR weights, Frigate image, llama.cpp binary, D-Fire, fall-video hosts) are not downloaded; each awaits approval.

## Next

1. Owner reviews P1 and the download plan.
2. Spike B0 first: can temporal token pruning run in a fast quantized runtime on 6 GB? It decides
   the shape of P3, so it moves ahead of the remaining P2 bake-offs.
3. P2: detector bake-off (B3), pose and fall (B4), fire and smoke (B5), runtimes (B6), ingest (B7).

## Open items for the owner

- Phone model and Android version for the Bitchat test; whether a Meshtastic radio exists
  (without one, Meshtastic is evaluated on paper only).
- Patch the Bitchat fork to authenticate its API (owner's task, separate session).
- Remove the committed face index and LAN addresses from `ai-surveillance`, including history
  (owner's task, separate session).
