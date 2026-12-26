# Architecture

How Oculyx works today. Reasons for the choices are in [DECISIONS.md](DECISIONS.md), measurements in
[BENCHMARKS.md](../BENCHMARKS.md).

## The idea in one paragraph

Two models share a 6 GB graphics card. A small, fast one finds people in every picture, ten times a second, and a
simple rule on the shape of their outline notices when somebody may have fallen. Only then a large, slow one looks at
the few seconds around that moment and says how likely a fall is. The rule is tuned to miss little, the large model to
remove false alarms, and everything in between is written to a database first, so that no failure can make a fall
disappear silently.

## Data flow

```mermaid
flowchart TB
    CAM[camera or video] --> DET[RF-DETR Nano<br/>10 pictures a second]
    DET --> TRK[tracker<br/>same person over time]
    TRK --> RULE[fall rule]
    TRK --> SCENE[scene monitor<br/>upright, low, out of view]
    RULE -->|possible fall| SCENE
    SCENE -->|incident, still unchecked| DB[(SQLite)]
    SCENE -->|2 to 5 seconds of pictures| EV[evidence worker<br/>picture, clip, Qwen3-VL-2B]
    EV -->|files| DISK[(evidence folder)]
    EV -->|score, then a sentence| DB
    DB --> ALERT[alerts<br/>what is due now?] --> DB
    DB --> PUSH[phone: ntfy or webhook]
    DB --> API[FastAPI] --> UI[React dashboard]
    DB --> ASK[questions]
    ASK --> API
```

The database is the only meeting point: whoever finds something out writes it there, and everyone else reads it there.
Live pictures go to the dashboard from memory and are never written to disk.

## What happens in a fall

```mermaid
sequenceDiagram
    participant R as Camera, detector, rule
    participant D as SQLite
    participant E as Evidence worker
    participant A as Alerts
    Note over R: the outline drops, stays low<br/>and lies still for 0.8 s
    R->>D: incident, "pending"
    Note over R: 0.5 s more, to see what comes next
    R->>E: the pictures around it
    E->>D: one picture
    E->>D: score: confirmed, unconfirmed or rejected
    A->>D: anything due? (four times a second)
    A->>A: alert, unless rejected
    E->>D: the clip, then one sentence
    A->>A: remind after 1 and 5 minutes<br/>if still down and nobody responded
    R->>D: upright again, or lost from view
```

The order in the evidence worker is deliberate: encoding the clip takes two to three seconds, and nobody should lie on the
floor for longer because of a file. The [measured way from a fall to the message](../BENCHMARKS.md#from-the-fall-to-the-message)
is about four seconds.

If no verdict arrives within 15 seconds, the alert is raised without it. The camera loop never waits for the evidence
worker, the alerts or the network.

## One process, several threads

| Thread | Work | If it fails |
|---|---|---|
| camera loop | read, detect, track, decide, store | tried again after a pause, 2 s growing to 60 s |
| evidence worker | picture, verdict, clip, description | the incident stays, marked unconfirmed, and is alerted |
| alerts | decides four times a second what is due | logged; tried again a moment later |
| delivery | sends to the phone | eight tries over about four minutes, then marked as failed |
| health | camera, view, speed, battery, disk | logged; tried again the next second |
| retention | deletes what is too old, every hour | logged; tried again an hour later |
| web server | dashboard and API | the program ends |

A lock on the data folder makes sure that only one Oculyx watches. Other processes, such as `oculyx ask`, can read at the
same time.

**Both models are loaded before watching begins.** Loading the vision model next to a running camera slows the detector to
three to five pictures a second, with gaps of up to two seconds, and a fall was missed that way.

**The computer must not get in the way, nor the program in the computer's.** Windows runs programs without a visible window on
the slowest cores and sends an idle computer to sleep; while a camera is watched, Oculyx refuses both. PyTorch gets one thread,
because its others would only wait, and keep nine processor cores busy with it
([D-029](DECISIONS.md#d-029-full-speed-awake-and-no-busy-waiting)).

**Stopping finishes the work.** Ctrl+C, `kill`, a service manager and `docker stop` all do the same: no more pictures are read,
an incident that is being checked gets its verdict, and the session is closed.

## The fall rule

One small state machine per tracked person, in
[`rules/fall.py`](../packages/oculyx-perceive/src/oculyx/perceive/rules/fall.py):

```mermaid
stateDiagram-v2
    [*] --> Watching
    Watching --> Dropped: DROP - in 1.2 s the box lost 35% of its height,<br/>or went from upright to lying in 0.7 s,<br/>or its top came down by 30% of the body length
    Dropped --> Candidate: LOW and STILL - wider than high,<br/>or the head came down by 75% of the body length,<br/>and hardly moving for 0.8 s
    Dropped --> Candidate: unseen for 1 s, not at the picture's edge
    Dropped --> Watching: none of these within 4 s
    Candidate --> Watching: 8 s pause
```

A track that breaks during a fall, which is when the box changes most, is continued by a new track that starts nearby
within two seconds. Otherwise the person on the floor would have no past.

## Three separate questions

One list of states could not say "the person is down, and it is not certain that they fell". So each incident has three answers,
each from the part that can know it:

| Question | Answers | Decided by |
|---|---|---|
| What became of the person? | down, upright again, lost from view | the scene monitor, from the outline |
| Was it a fall? | pending, confirmed, unconfirmed, rejected | the vision model's score |
| Was it really one? | real, false alarm | you, and your answer outranks the model |

```mermaid
stateDiagram-v2
    state "What became of the person?" as outcome {
        [*] --> Down
        Down --> Upright: upright for 1 s, at 60% of the earlier height,<br/>and the head has come up again
        Down --> Lost: not seen for 5 s
        Lost --> Down: seen again within 60 s
    }
    state "Was it a fall?" as verdict {
        [*] --> Pending
        Pending --> Confirmed: score of 0.7 or more
        Pending --> Unconfirmed: in between, no answer, or model unavailable
        Pending --> Rejected: score below 0.3
    }
```

"Lost from view" is its own answer because detectors often lose people on the floor: calling that "left the room" would be
a false all-clear. Only *rejected* keeps an alert from being raised. Uncertainty never does.

Somebody on the floor often sets off the rule again while trying to get up. Within five minutes that is the same incident. It
is a new one if the first was dismissed: somebody who lay down on a bed, which was judged harmless, can still fall out of it.
When the person is upright again, all their open incidents are closed.

The score is the vision model's own probability of the word "yes" as its first word. That costs a single pass through the
model, and allows three answers instead of two. It is not a calibrated probability: 0.7 does not mean that 70% of such
moments are falls.

## Database

```mermaid
erDiagram
    sessions ||--o{ incidents : "has"
    sessions ||--o{ observations : "has"
    incidents ||--o{ alerts : "raises"
    incidents ||--o| incident_text : "can be searched by"
    sessions {
        int id PK
        bool live "a camera, not a video"
        text source "without password"
        real started "Unix time"
        real watched_s "updated every 5 s"
        text status "running, stopped, interrupted ..."
    }
    incidents {
        text id PK
        int session_id FK
        int person "a number, not an identity"
        real ts_start "seconds into the session"
        real ts_detect
        real wall "Unix time of ts_start"
        text outcome "down, recovered, lost"
        real outcome_ts
        real last_seen_ts
        text verification "pending, confirmed, unconfirmed, rejected"
        real probability "the model's score"
        text model "name, settings and prompt version"
        text description "one sentence"
        text review "real, false_alarm or empty"
        text keyframe "file name"
        text clip "file name"
    }
    observations {
        int id PK
        int session_id FK
        real ts
        text kind "entered, left, low, upright, fall ..."
        int person
        text incident_id
    }
    alerts {
        int id PK
        text incident_id FK "empty for problems with the monitor"
        text kind "fall, still_down, recovered, camera_lost ..."
        int severity
        text delivery "local, queued, sent, failed"
        int attempts
        real acknowledged
    }
    incident_text {
        text incident_id
        text body "full-text index of the description"
    }
```

- **Crash safety.** An incident is stored the moment it is suspected, before any model checks it. After a crash, open
  sessions are marked interrupted and missing verdicts unconfirmed.
- **Alerts are an outbox.** Each is stored before it is sent, so a crash delays a message but does not lose it. The price is
  that a message can arrive twice.
- **The database is never changed silently.** A store from an older version is refused with a message;
  `oculyx db upgrade` makes a copy and upgrades it.

## Answering questions

"Did anyone fall near the bed last night?" is answered in three steps
([`ask.py`](../packages/oculyx-memory/src/oculyx/memory/ask.py),
[`when.py`](../packages/oculyx-memory/src/oculyx/memory/when.py)):

```mermaid
flowchart TB
    Q["Did anyone fall near the bed last night?"] --> W["when: last night<br/>becomes 21:00 to 06:00"]
    W -->|SQL, index on time| C[incidents in that time]
    Q --> I["what: how long, before, after,<br/>got up, the latest, or which"]
    Q --> P["which: what is left, 'bed'"]
    C --> F{vision model<br/>loaded?}
    P --> F
    F -->|yes| M[it reads each description:<br/>does it fit 'bed'?]
    F -->|no| T[full-text search<br/>for the word]
    M --> A[answer from<br/>database rows]
    T --> A
    I --> A
```

1. **Time first, in the database.** It is exact, costs a millisecond, and leaves few descriptions to read. The answer names
   the exact time that was used, because "last week" can be read in two ways.
2. **Then meaning.** The vision model that is already in memory judges each description against what is left of the question.
   No second model, no vector database and nothing to keep in step. It takes about 0.6 seconds for 32 descriptions; a
   possible fall that comes in meanwhile waits for one such batch at most.
3. **The answer is built from rows, never written by a model.** It therefore cannot report an event that was not stored.

An answer must not sound better than the facts. It says for how long nobody was watching in the asked time, how many
incidents did not fit a search, and if none fits it lists them all instead of saying "no".

## When something goes wrong

A monitor that sees nothing looks exactly like a quiet room, so every such case is reported on the dashboard and alerted:

| Problem | Noticed after | What happens |
|---|---|---|
| no picture from the camera | 10 s | tried again until it is back; then you are told how long nothing was seen |
| too dark, or lens covered | 10 s | reported while it lasts |
| fewer than 3 pictures a second | 30 s | reported: measured, falls are missed below that |
| vision model missing or failing | at once | every fall is alerted as "possible"; loading is tried again at the next incident |
| graphics memory full | at once | that check ends without a verdict; the fall is alerted |
| too many incidents at once | at once | kept without a clip or verdict, and alerted |
| battery low, disk almost full | at once | reported while it lasts |
| a crash between a fall and its alert | at the next start | the incident is there, marked unconfirmed; the message is sent late |
| a false alarm, and then a real fall | at once | a new incident: the first does not stand in its way |
| Oculyx itself stops or crashes | - | **nobody is told.** Use a service manager to restart it |

Every row but the last has a test, so that this table stays true:

- camera: `test_a_camera_that_goes_silent_is_noticed_and_welcomed_back` ([app](../packages/oculyx-app/tests/test_service.py)),
  `test_camera_reconnects_and_the_gap_stays_in_the_timestamps` ([perceive](../packages/oculyx-perceive/tests/test_source.py))
- view: `test_a_view_in_which_nobody_could_be_seen_is_named` ([perceive](../packages/oculyx-perceive/tests/test_view.py))
- speed: `test_a_computer_that_is_too_slow_says_so` ([app](../packages/oculyx-app/tests/test_service.py))
- vision model: `test_any_reasoner_problem_keeps_the_incident`, `test_a_vision_model_that_fails_to_load_is_tried_again`
  ([app](../packages/oculyx-app/tests/test_run.py))
- graphics memory: `test_a_full_graphics_card_ends_the_check_but_not_the_program`
  ([reason](../packages/oculyx-reason/tests/test_reasoner.py)), and tried
  [on the real card](../BENCHMARKS.md#a-full-graphics-card)
- many incidents: `test_more_falls_than_the_vision_model_can_check_are_all_kept`
  ([app](../packages/oculyx-app/tests/test_run.py))
- battery and disk: `test_problems_are_alerted_once_and_not_repeated_when_they_flicker`
  ([app](../packages/oculyx-app/tests/test_service.py))
- a fall after a false alarm: `test_someone_can_fall_out_of_the_bed_that_they_lay_down_on`
  ([app](../packages/oculyx-app/tests/test_run.py))
- crash: `test_restart_keeps_the_incident_and_marks_the_lost_verdict`
  ([memory](../packages/oculyx-memory/tests/test_memory.py)),
  `test_a_crash_between_raising_and_sending_only_delays_the_push`
  ([alerts](../packages/oculyx-alerts/tests/test_manager.py))

## Fitting into 6 GB

The detector stays loaded; the vision model is quantised to 4 bits (NF4), which takes less than half of the memory of
16-bit weights and did not cost accuracy here. The allocator is capped, because Windows otherwise moves graphics memory to
main memory without an error and a check takes thirty times longer. Memory, speed and the comparison are in
[BENCHMARKS.md](../BENCHMARKS.md).

## Safe by default

- The API listens on `127.0.0.1` only. Any other address is refused at start unless a long access token is set.
- Other websites cannot drive it: the `Host` header is checked, every change needs a custom header, and the page may load
  nothing from elsewhere.
- What the vision model writes is treated as untrusted text: stored and shown, never acted on.
- No telemetry, no face recognition, no recognising people again. See [THREAT_MODEL.md](THREAT_MODEL.md) and
  [PRIVACY.md](PRIVACY.md).

## Measuring

```mermaid
flowchart LR
    S[labelled clips] --> R[runner]
    SYS[system under test] --> R
    R --> M[matching and metrics]
    M --> J[record with hardware,<br/>commit and settings]
    J --> T[tables in BENCHMARKS.md]
    J --> G{as good as the<br/>stored baseline?}
```

The benchmark runs the product's own detector, tracker, rule, prompt and settings, so the two cannot drift apart. CI fails
if a table differs from its record.

## The packages, and what each may use

```mermaid
flowchart BT
    core["<b>core</b><br/>settings, types, interfaces"]
    memory["<b>memory</b><br/>SQLite store, questions"]
    perceive["<b>perceive</b><br/>source, detector, tracker, rule"]
    events["<b>events</b><br/>scene monitor"]
    reason["<b>reason</b><br/>vision model"]
    alerts["<b>alerts</b><br/>when, and to whom"]
    api["<b>api</b><br/>HTTP, access control, dashboard"]
    app["<b>app</b><br/>the program: puts everything together"]
    bench["<b>bench</b><br/>measures the product"]
    perceive & events & reason --> core
    alerts --> core & memory
    api --> core & memory
    app --> perceive & events & reason & alerts & api
    bench --> perceive & events & reason
```

An arrow means "uses"; those that follow from others are left out. The parts that see, judge, remember and alert do not
know each other; only `app` joins them, and the benchmark uses the product, never the other way round.
[`check_repo.py`](../tools/check_repo.py) compares every import with what the package declares and refuses circles, so this
picture cannot quietly become wrong.

## Where things are

```
packages/
  oculyx-core/      settings, types, interfaces, hardware, power, logging
  oculyx-perceive/  video sources, detector, tracker, fall rule, "can the camera see anything?"
  oculyx-events/    scene monitor: people, posture, outcome of a fall
  oculyx-reason/    vision model, prompts, choice of pictures
  oculyx-memory/    SQLite store, upgrades, questions
  oculyx-alerts/    when to alert, delivery to a phone
  oculyx-api/       HTTP API, access control
  oculyx-app/       the `oculyx` command, camera loop, health, retention
  oculyx-bench/     labels, metrics, runner, verified downloads, tables
apps/dashboard/     React page, built into oculyx-api; src/demo plays a recording in place of the server
experiments/        scripts behind the comparisons in BENCHMARKS.md
bench/              records, baselines, list of downloads with checksums
tools/              repository checks, API reference generator, labelling page
```

Detector, tracker, rule and vision model are used only through the small interfaces in
[`interfaces.py`](../packages/oculyx-core/src/oculyx/core/interfaces.py), so each can be replaced without touching the
others.
