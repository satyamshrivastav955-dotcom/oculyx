"""Turns downloaded videos and labels into an evaluation suite: `oculyx-bench prepare gmdcsa24`.

The videos come from the datasets' own hosts, the moments at which each fall starts and ends from OmniFall
(CC-BY-NC-4.0, for evaluation only). There a fall, class 1, starts with the first frame in which the movement
visibly departs from normal activity and ends when the body has come to rest. In a video without such a moment
nothing may be reported.

HARE is cut into clips of one action each and says only which action it is. A clip of a fall is therefore
labelled as one fall from its first to its last moment.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import cv2

from oculyx.bench.schema import LABEL_SCHEMA

FALL_CLASS = "1"
# The videos and the authors' notes. Nothing else is taken, so an archive cannot write outside its folder.
_WANTED = re.compile(r"Subject \d+/((ADL|Fall)/\d+\.mp4|(ADL|Fall)\.csv)")


class PrepareError(RuntimeError):
    pass


@dataclass(frozen=True)
class Source:
    labels: str  # in datasets/omnifall/labels
    suffix: str  # of the videos
    archive: str = ""  # that holds them, if they are not downloaded one by one


SOURCES = {
    "gmdcsa24": Source("GMDCSA24.csv", ".mp4", "datasets/gmdcsa24/GMDCSA24-v2.0.zip"),
    "caucafall": Source("caucafall.csv", ".avi"),
}
DATASETS = [*SOURCES, "hare"]
HARE_PARTS = ("val", "test")  # the same clips as in bench/hare-clips.sha256


def prepare(name: str, data: Path) -> tuple[int, int]:
    """Write `suites/<name>`: one label file per video. Returns how many clips and how many falls."""
    if name == "hare":
        return _prepare_hare(data)
    source, suite = SOURCES[name], data / "suites" / name
    if source.archive:
        _unpack(data / source.archive, suite / "media")
    clips: dict[str, list[dict[str, str]]] = defaultdict(list)
    with (data / "datasets" / "omnifall" / "labels" / source.labels).open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            clips[row["path"]].append(row)
    videos = {path: f"media/{path.replace('_', ' ')}{source.suffix}" for path in clips}
    _require(suite, list(videos.values()))
    falls = 0
    for path, rows in clips.items():
        fps, duration = _length(suite / videos[path])
        events = [
            {
                "label": "fall",
                "start_s": round(min(float(r["start"]), duration), 3),
                "end_s": round(min(float(r["end"]), duration), 3),
                "notes": "OmniFall class 1",
            }
            for r in sorted(rows, key=lambda r: float(r["start"]))
            if r["label"] == FALL_CLASS
        ]
        falls += len(events)
        dataset, subject = rows[0]["dataset"], int(rows[0]["subject"])
        doc = {
            "schema": LABEL_SCHEMA,
            "clip": videos[path],
            "fps": fps,
            "duration_s": round(duration, 3),
            "camera_id": f"{dataset}_s{subject}",
            "annotator": "omnifall",
            "conditions": {
                "source": f"omnifall:{dataset}",
                "subject": subject,
                "camera": int(rows[0]["cam"]),
            },
            "events": events,
        }
        label_file = suite / f"{path.replace('/', '__')}.json"
        label_file.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return len(clips), falls


def _prepare_hare(data: Path) -> tuple[int, int]:
    suite = data / "suites" / "hare"
    with (data / "datasets" / "hare" / "hare_day_split.csv").open(encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["split"] in HARE_PARTS]
    _require(suite, [f"media/{r['rel_path']}" for r in rows])
    for row in rows:
        fps, duration = _length(suite / "media" / row["rel_path"])
        fall = row["class"] == "Fall"
        whole = {"label": "fall", "start_s": 0.0, "end_s": round(duration, 3), "notes": "the whole clip"}
        folder, file = row["rel_path"].split("/")[-2:]
        doc = {
            "schema": LABEL_SCHEMA,
            "clip": f"media/{row['rel_path']}",
            "fps": fps,
            "duration_s": round(duration, 3),
            "camera_id": "hare",
            "annotator": "hare",
            "conditions": {
                "source": "hare",
                "shows": row["class"],
                "person": row["participant"],  # a made-up name, empty where the authors could not tell
                "recording": _recording(file),
                "part": row["split"],
            },
            "events": [whole] if fall else [],
        }
        (suite / f"{folder}__{file}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return len(rows), sum(r["class"] == "Fall" for r in rows)


def _recording(file: str) -> str:
    """HARE names a clip after the recording it was cut from: `0713 (4)(10).mp4`, `0612-10.mp4`,
    `fl_23_02_2025_18_58_12_00000000160000000.mp4` or `00000000159000000.mp4-24.mp4`."""
    name = file.partition(".")[0]
    if camera_file := re.search(r"_(0{6,}\d+)$", name):
        return camera_file[1]
    return re.sub(r" ?\(\d+\)$|-\d+$", "", name)


def _require(suite: Path, videos: list[str]) -> None:
    if missing := [v for v in videos if not (suite / v).is_file()]:
        raise PrepareError(f"{len(missing)} videos are missing, for example {suite / missing[0]}")


def _unpack(archive: Path, media: Path) -> None:
    """Leaves complete files alone: cached detections belong to a file with its date."""
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            name = info.filename.partition("/")[2]  # without the archive's own top folder
            target = media / name
            if not _WANTED.fullmatch(name) or (target.is_file() and target.stat().st_size == info.file_size):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as packed, target.open("wb") as out:
                shutil.copyfileobj(packed, out)


def _length(video: Path) -> tuple[float, float]:
    cap = cv2.VideoCapture(str(video))
    fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    if fps <= 0 or frames <= 0:
        raise PrepareError(f"cannot read the length of {video}")
    return fps, frames / fps
