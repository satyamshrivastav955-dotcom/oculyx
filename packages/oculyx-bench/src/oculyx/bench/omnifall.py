"""Turn OmniFall segment labels plus the original dataset's videos into an Oculyx suite.

OmniFall (CC-BY-NC-4.0, evaluation use only) publishes temporal activity labels for several staged
fall datasets but not their videos, which must come from the original hosts. This module joins the two.
A fall event is OmniFall class 1 ("fall"): it starts at the first frame where the motion visibly
diverges from normal activity and ends when inertia-driven movement stops. Every video with no fall
segment becomes a negative clip, which is what makes false-alert measurements possible.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import cv2

from oculyx.bench.schema import LABEL_SCHEMA

FALL_CLASS = 1


class ImportError_(RuntimeError):  # noqa: N818 - avoid shadowing the builtin ImportError
    pass


def _probe(path: Path) -> tuple[float, float]:
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    finally:
        cap.release()
    if fps <= 0 or frames <= 0:
        raise ImportError_(f"cannot read frame rate or length of {path}")
    return fps, frames / fps


def import_dataset(
    labels_csv: Path,
    dataset: str,
    media_root: Path,
    out_dir: Path,
    path_replace: tuple[str, str] = ("", ""),
    camera_prefix: str | None = None,
) -> dict:
    """Write one label JSON per video under `out_dir`. Returns counts for the caller to log."""
    segments: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    meta: dict[str, dict] = {}
    with labels_csv.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["dataset"].lower() != dataset.lower():
                continue
            segments[row["path"]].append((int(row["label"]), float(row["start"]), float(row["end"])))
            meta[row["path"]] = {"subject": int(row["subject"]), "cam": int(row["cam"])}
    if not segments:
        raise ImportError_(f"no rows for dataset {dataset!r} in {labels_csv}")

    out_dir.mkdir(parents=True, exist_ok=True)
    old, new = path_replace
    written, missing, falls = 0, [], 0
    for path, segs in sorted(segments.items()):
        rel = path.replace(old, new) if old else path
        media = media_root / f"{rel}.mp4"
        if not media.exists():
            missing.append(str(media))
            continue
        fps, duration = _probe(media)
        events = [
            {
                "label": "fall",
                "start_s": round(min(s, duration), 3),
                "end_s": round(min(e, duration), 3),
                "notes": "OmniFall class 1",
            }
            for lab, s, e in sorted(segs, key=lambda x: x[1])
            if lab == FALL_CLASS
        ]
        falls += len(events)
        clip = media.relative_to(out_dir) if media.is_relative_to(out_dir) else media
        clip_id = path.replace("/", "__").replace(" ", "_")
        doc = {
            "schema": LABEL_SCHEMA,
            "clip": clip.as_posix(),
            "fps": fps,
            "duration_s": round(duration, 3),
            "camera_id": f"{camera_prefix or dataset}_s{meta[path]['subject']}",
            "annotator": "omnifall",
            "conditions": {
                "source": f"omnifall:{dataset}",
                "subject": meta[path]["subject"],
                "camera": meta[path]["cam"],
            },
            "events": events,
        }
        (out_dir / f"{clip_id}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        written += 1
    return {"clips": written, "falls": falls, "missing": missing}
