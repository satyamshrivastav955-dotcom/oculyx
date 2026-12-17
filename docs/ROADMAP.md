# Roadmap

Last updated: 2026-12-22.

## Goal

A fall monitor for a home with an elderly person. It runs offline on the family's own hardware,
rarely raises a false alert, and can answer what happened.

**Central question:** how far can false alerts be cut without missing falls, on a 6 GB laptop GPU?

**Rule for new work:** a feature goes in only if it helps that family and we can measure whether it did.

## Where we are

| Area | State |
|---|---|
| Research, decisions, foundations (P0, P1) | done |
| Detector, tracker, box fall rule, GMDCSA24 suite | working |
| VLM confirmation of fall candidates | working; gain not established |
| Pose, event store, alerts, web page | not started |

Baseline on the held-out subject (BENCHMARKS.md section 4): the box rule found 14 of 17 falls with
5 false alerts; with VLM confirmation, 14 of 17 with 4. The clips are short and staged, so this says
nothing yet about the false-alert rate in a real home.

## The comparison that drives the project

Each step runs on the same clips and splits. A more expensive step stays only if it beats the one
before it. Negative results are published.

| Step | Fall decision | State |
|---|---|---|
| A | Box-geometry rule | measured |
| B | A + VLM confirmation | measured, not conclusive |
| C | Pose-based rule (D-016) | next |
| D | Small temporal classifier on pose sequences | V2 |

Evaluation rules:
- Subject 4 has already been used once as the held-out set. Any later result on it says so.
- For C and D, also report leave-one-subject-out, and add a second public set or our own recordings
  before claiming an improvement.
- D trains only on data and labels whose licence allows it (D-016). OmniFall labels are evaluation only.

## V1: one path, end to end (by 2026-12-31)

`camera -> detect and track -> pose -> fall decision -> VLM description -> event store -> alert -> web page`

| # | Work | Done when |
|---|---|---|
| 1 | Back up and fix CI | work committed and pushed; CI green on Ubuntu and Windows |
| 2 | Pose backend and pose rule (step C) | licence of the pose weights confirmed; A and C compared in BENCHMARKS.md |
| 3 | SQLite event store (D-015 states) | a candidate survives a restart; a recorded delivery is not resent |
| 4 | One phone alert with a keyframe (ntfy) | a fall in a test clip reaches the phone |
| 5 | Event page | lists events with time, keyframe, description and confirmed/unconfirmed |
| 6 | Demo video and README | a stranger can run the demo from the README |

If time runs short, cut 5 before 3 or 4. Step 2 is the main result and is not cut; a pose rule that
does not win is still a result.

## V2: trustworthy (during the semester)

- Record our own clips, including hard negatives: lying down, sitting fast, picking things up
  (docs/RECORDING_PROTOCOL.md, docs/CONSENT_FORM.md). Falls only onto a mattress.
- Temporal classifier on pose sequences (step D).
- Search past events by time and by question.
- 24-hour run in a real room to measure false alerts per camera-day.
- Failure tests: kill the reasoner, disconnect the camera, fill the disk.
- Runtime without PyTorch: ONNX detector and pose, llama.cpp for the VLM (D-014).

## V3: only if V2 works

- Intrusion zones.
- Token pruning on long clips, measured for answer quality as well as cost (D-008, D-013).
- Packaged install.

## Deferred

Fire and smoke, Frigate comparison, Bitchat and Meshtastic adapters, MQTT and Home Assistant, landing
page. Never: face recognition or re-identification (D-003).

## Ideas taken from earlier projects

| From | Taken | Left out |
|---|---|---|
| foveal-vlm | time-aware event search (V2) | foveation and custom KV cache, unless a measurement calls for them |
| argus | token pruning experiment (V3) | its 39.9% reduction is not an Oculyx claim: accuracy was not measured, and it ran on a 16 GB T4 |
| ai-surveillance | phone alert with a keyframe | face recognition, re-identification, fight, smoking and phone-use detection |

## Blocked on the owner

- Recorded clips, or approval to download a second public fall dataset.
- Approval for any new download: pose weights, llama.cpp binary.
- Phone for the alert test.

## Open items for the owner

- Remove the committed face index and LAN addresses from `ai-surveillance`, including history
  (separate session). The repository is public.

## Not verified yet

- CI has never passed: the only run (2026-11-03) failed because `astral-sh/setup-uv@v10` did not resolve.
- The labelling page has not been used with real recordings.
