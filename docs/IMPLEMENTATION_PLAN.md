# V1 implementation plan (2026-12-23 to 2026-12-31)

Scope and reasons are in [ROADMAP.md](ROADMAP.md). This file says what to build, in what order, and
how to tell it is finished.

## Target

`oculyx run --source <video or camera>` detects a fall, describes it, stores it, sends one alert to a
phone and shows it on a local web page. BENCHMARKS.md compares the box rule with a pose rule.

## Already in place

- Contracts in `oculyx.core.types` and `oculyx.core.interfaces` (`Detector`, `Tracker`, `EventRule`,
  `Reasoner`, `EventStore`, `AlertTransport`). New code implements these.
- `PerceivePipeline` with a 6 s frame ring buffer, `IoUTracker`, `FallRule`.
- A Transformers reasoner and the evaluation harness with a detection cache.

## Day by day

| Date | Work | Done when |
|---|---|---|
| Dec 23 | Push the branch, open a pull request, fix whatever CI finds. Confirm the licence of the pose weights (D-016). | CI green on both systems; pose backend chosen |
| Dec 24 | Pose backend and keypoint cache | keypoints cached for all 160 clips |
| Dec 25 | Pose fall rule, tuned on subjects 1-3 only | dev results recorded |
| Dec 26 | Freeze, run subject 4, write up both rules and their errors | BENCHMARKS.md table: box vs pose |
| Dec 27 | Event store | restart test passes |
| Dec 28 | `oculyx run`, keyframes, phone alert | a test clip raises one alert on the phone |
| Dec 29 | Event page | events listed with keyframe and status |
| Dec 30 | README, demo video | a clean clone can run the demo |
| Dec 31 | Buffer, and study the code | you can explain every stage and every number |

## Work items

### 1. Pose (packages/oculyx-perceive)
- `core/types.py`: add optional `keypoints` (x, y, score) to `Detection`; existing code keeps working.
- `perceive/detectors.py`: pose adapter. First candidate RF-DETR keypoint, then MediaPipe (D-016).
- `perceive/bench_system.py`: the cache stores only boxes today; store keypoints too and put the
  pose model in the cache key.
- `perceive/tracking.py`: keep keypoints on tracked detections.

### 2. Pose rule (`perceive/rules/fall_pose.py`)
- Signals: torso angle from vertical, downward speed of the hips scaled by body height, stillness
  after the drop.
- Missing or low-score joints: skip the frame; never guess. Count how often this happens.
- Same `EventRule` interface as `FallRule`, so the two are swappable.
- Tests: fall, slow lie-down, fast sit, bend, occluded legs (synthetic keypoint sequences).

### 3. Event store (new package `oculyx-memory`)
- SQLite in WAL mode, implementing `EventStore`.
- States: `candidate -> assessing -> confirmed | rejected | unconfirmed -> alerted` (D-015).
- A delivery key per event and transport, so a restart does not resend a recorded delivery.
  A crash between sending and recording can still send twice; for a fall alert that is the right
  side to err on.
- `search` starts as time range plus text match.

### 4. App process and alerts (new packages `oculyx-api`, `oculyx-alerts`)
- `oculyx run` wires source -> pipeline -> store -> reasoner -> alert.
- V1 runs in one process with the reasoner on a worker thread; the three-process split (D-015) is V2.
- Reasoner error or timeout: alert as `unconfirmed`. A rejected candidate is stored, not alerted.
- ntfy transport. Use a self-hosted server on the local network. The public ntfy.sh server would
  send pictures of a home to a third party, which contradicts the offline goal.

### 5. Event page (`oculyx-api`)
- FastAPI and one plain HTML page. No front-end framework in V1.
- Loopback by default. Reaching it from a phone needs the access token (D-005).

## Rules while building

- Work on a branch; every step ends with tests, lint and a commit.
- Never tune on subject 4. It has been used once; say so wherever the new number appears.
- Numbers are quoted only if they are in BENCHMARKS.md.
- No feature outside this list before Dec 31.

## If time runs short

Cut the event page first, then the VLM description in the live path. Keep the pose comparison, the
event store and the phone alert.

## Needs your approval

- Downloading the pose weights and the ntfy server.
- A phone on the same network for the alert test.
