# Recording protocol

Goal: a small, honestly labelled set of clips from your own cameras, so Oculyx is measured on the
footage it will actually see and not only on public datasets. Targets below are minimums for
numbers worth quoting; with fewer events, report counts and intervals, not percentages.

## Before anyone is recorded

1. Every person on camera is an adult who has read and signed [CONSENT_FORM.md](CONSENT_FORM.md).
   Keep signed forms offline, outside this repository.
2. Staged falls only by healthy young adults, on a crash mat with extra padding, with a spotter.
   **No elderly people. No minors.** Stop at any sign of discomfort.
3. Fire and smoke are simulated only: a phone or tablet showing fire/smoke video held in view, a
   smoke pen or incense in a ventilated room. No real flame is lit for a recording.
4. Clips stay on your machine under `data/` (gitignored). Never upload them, never commit them.

## Camera setup (record the conditions in each label file)

- Use the camera you will deploy. Record 1080p or the camera's native rate at its real frame rate.
- At least two placements: ceiling-ish (2.2 to 2.6 m, angled down) and wall-mounted (1.5 to 2 m).
- At least two rooms, e.g. living room and corridor or kitchen.
- Lighting: day, evening with lamps, night with infrared if the camera has it.

## What to record

| Class | Minimum | Variety required |
|---|---|---|
| Fall (staged) | 30 | forward, backward, sideways, slump from a chair, slow collapse; at least 3 people; both placements |
| Intrusion | 20 | entering through the door and window area, at day and night; walking, crouching; 1 and 2 people |
| Fire / smoke (simulated) | 10 | different positions and sizes, day and night |
| **Hard negatives** | 40 | sitting down fast, bending to pick things up, lying on the sofa on purpose, exercising, a pet, door opening, lights switching, TV flicker, kettle steam, curtain moving |
| **Quiet hours** | 6 hours total | ordinary background footage across day, evening and night, with nothing labelled |

Quiet hours are what make *false alerts per camera-day* meaningful. Cut clips around events as you
like, but keep the quiet hours as continuous footage.

## Procedure per clip

1. Start recording, wait 5 s, perform one scenario, wait 5 s, stop.
2. File name: `<room>_<class>_<nn>.mp4` (for example `corridor_fall_07.mp4`). No names of people.
3. Label with `tools/labeller/index.html` (see [LABEL_FORMAT.md](LABEL_FORMAT.md)), save the JSON
   beside the clip, and fill `conditions` honestly.
4. Run the validator: `uv run oculyx-bench run --suite mine --suite-dir data/suites/mine --system null`.

## Splits and honesty rules

- Decide splits **before** looking at results: roughly 30% calibration (thresholds may be tuned
  here), 70% test (never tuned on, touched once per reported number).
- Split by *session and person*, never by random clip, because consecutive takes of the same scene
  are nearly identical and leak.
- Report n for every number. With 30 falls, a single miss moves recall by about 3 points.
- Report failures and misses by category (which fall type, which light), not only the average.

## Layout

```
data/suites/mine/
  corridor_fall_07.mp4
  corridor_fall_07.json
  ...
```
