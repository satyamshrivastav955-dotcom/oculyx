# Label format (`oculyx.labels/1`)

One JSON file per clip, placed next to the media file. The harness loads every `*.json` in a suite
directory.

```json
{
  "schema": "oculyx.labels/1",
  "clip": "kitchen_fall_01.mp4",
  "fps": 30,
  "duration_s": 42.5,
  "camera_id": "kitchen",
  "annotator": "initials",
  "conditions": {
    "lighting": "day",
    "camera_height_m": 2.4,
    "scene": "kitchen",
    "participants": 1,
    "notes": ""
  },
  "events": [
    {"label": "fall", "start_s": 18.2, "end_s": 21.0, "notes": "forward, onto mat"}
  ]
}
```

## Rules

- `label` is `fall`. Anything else is refused.
- Times are seconds from the start of the clip, `0 <= start_s <= end_s <= duration_s`.
- **Window meaning:** `start_s` is the moment the person begins to fall; `end_s` is when they have stopped
  moving on the floor. A system is credited if it alerts inside `[start_s - tolerance, end_s + tolerance]`,
  and its delay is measured from `start_s`.
- A clip without a fall has `"events": []`. Record plenty of them: false alarms come from these, and a set made
  only of falls cannot measure them.
- Never put names, faces or addresses in `notes`, and do not commit labels together with media.

## Tooling

Open `tools/labeller/index.html` in a browser (works offline, no upload). Load a clip, mark windows
with the keyboard, export the JSON, and save it next to the clip.
Validate a suite with `uv run oculyx-bench run --suite mine --suite-dir path --system null`
(loading fails with a precise message on any invalid file).
