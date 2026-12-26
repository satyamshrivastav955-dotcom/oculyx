# Recording your own test clips

Public datasets are staged by other people in other rooms. A few of your own clips show how Oculyx does with your
camera, your room and your furniture. With fewer falls than below, report counts, not percentages.

## Before anyone is recorded

1. Everybody on camera is an adult who has read and signed [CONSENT_FORM.md](CONSENT_FORM.md). Keep the signed
   forms outside this repository.
2. Falls are staged only by healthy young adults, on a crash mat with extra padding, with somebody beside them.
   **No elderly people, no minors.** Stop at any discomfort.
3. The clips stay on your computer, under `data/`, which Git ignores. Never upload or commit them.

## Camera

- Use the camera you will really use, at its normal picture rate, and place it as the
  [user guide](USER_GUIDE.md#place-the-camera) says.
- Two rooms and two heights if you can: about 1.7 m on a shelf, and near the ceiling looking down.
- By day, in the evening with lamps, and at night with infrared if the camera has it.

## What to record

| What | At least | Variety |
|---|---|---|
| Staged falls | 30 | forward, backward, sideways, from a chair, a slow collapse; three people or more |
| **Falls and getting up again** | 10 | after 5 to 60 seconds on the floor; no public clip used here shows both in one piece |
| **Harmless moments** | 40 | lying down on a bed or sofa, sitting down fast, picking something up, exercising on the floor, playing with a child or pet |
| **Ordinary hours** | 6 hours | nobody performs anything; day, evening and night |

Only the ordinary hours can say how many false alarms a day to expect.

## Each clip

1. Record 5 seconds, do one thing, record 5 more seconds.
2. Name it `<room>_<what>_<number>.mp4`, for example `corridor_fall_07.mp4`. No names of people.
3. Mark the falls with `tools/labeller/index.html` ([format](LABEL_FORMAT.md)) and save the JSON file next to the clip.
4. Check and score everything: `uv run oculyx-bench run --suite mine --suite-dir data/suites/mine --system shipped`.

## Fair numbers

- Before looking at any result, set aside clips of people and rooms that nothing is tuned on, and use them once.
- Never split two takes of the same scene between tuning and testing: they are nearly the same clip.
- Give the count behind every percentage, and list what was missed by kind of fall and light.
