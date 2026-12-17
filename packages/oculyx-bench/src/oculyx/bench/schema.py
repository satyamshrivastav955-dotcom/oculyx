"""Label and prediction formats. The on-disk label format is documented in docs/LABEL_FORMAT.md."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

LABEL_SCHEMA = "oculyx.labels/1"
LABELS = ("fall", "fire", "smoke", "intrusion")


@dataclass(frozen=True)
class LabelledEvent:
    label: str
    start_s: float
    end_s: float
    notes: str = ""


@dataclass(frozen=True)
class ClipRecord:
    """One clip plus its ground truth. `path` is the media file next to the label file."""

    clip_id: str
    path: Path
    fps: float
    duration_s: float
    camera_id: str
    events: tuple[LabelledEvent, ...] = ()
    conditions: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Prediction:
    """An alert raised by a system. `alert_time_s` is on the clip's media clock."""

    label: str
    alert_time_s: float
    confidence: float = 1.0


class LabelError(ValueError):
    pass


def load_label_file(path: Path) -> ClipRecord:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("schema") != LABEL_SCHEMA:
        raise LabelError(f"{path.name}: expected schema {LABEL_SCHEMA!r}, got {raw.get('schema')!r}")
    for key in ("clip", "fps", "duration_s", "camera_id", "events"):
        if key not in raw:
            raise LabelError(f"{path.name}: missing field {key!r}")

    duration = float(raw["duration_s"])
    events = []
    for i, ev in enumerate(raw["events"]):
        label, start, end = ev.get("label"), ev.get("start_s"), ev.get("end_s")
        if label not in LABELS:
            raise LabelError(f"{path.name}: event {i} has unknown label {label!r}; use {LABELS}")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            raise LabelError(f"{path.name}: event {i} needs numeric start_s and end_s")
        if not 0 <= start <= end <= duration + 1e-6:
            raise LabelError(
                f"{path.name}: event {i} window [{start}, {end}] is outside the clip (0..{duration})"
            )
        events.append(LabelledEvent(label, float(start), float(end), str(ev.get("notes", ""))))

    media = path.parent / raw["clip"]
    return ClipRecord(
        clip_id=path.stem,  # the label file name is unique within a suite; media names may repeat
        path=media,
        fps=float(raw["fps"]),
        duration_s=duration,
        camera_id=str(raw["camera_id"]),
        events=tuple(sorted(events, key=lambda e: e.start_s)),
        conditions=dict(raw.get("conditions", {})),
    )


def load_suite(directory: Path) -> list[ClipRecord]:
    files = sorted(directory.glob("*.json"))
    if not files:
        raise LabelError(f"no label files (*.json) found in {directory}")
    records = [load_label_file(f) for f in files]
    missing = [r.path.name for r in records if not r.path.exists()]
    if missing:
        raise LabelError(f"label files reference missing media: {missing}")
    return records
