"""Makes the recording that the online demo plays back (apps/dashboard/src/demo).

blur    joins acted clips of GMDCSA24 into short videos and blurs the person in every picture, the head
        beyond recognition. Oculyx only ever sees the blurred videos.
record  lets the real, running Oculyx watch them and stores what its API answers. Only two things are done by
        hand, as a user would: one false alarm is marked, and the older alerts are answered.
pack    keeps what the demo needs, smaller, and writes it to apps/dashboard/src/demo/media. Needs ffmpeg.

  python experiments/demo.py blur WORK
  cd WORK && oculyx --config demo.toml serve      # in another terminal, with an empty storage.data_dir
  python experiments/demo.py record WORK
  python experiments/demo.py pack WORK
"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

CLIPS = Path("data/suites/gmdcsa24/media")
MEDIA = Path("apps/dashboard/src/demo/media")
API = "http://127.0.0.1:8780/api/"
# Name: seconds that the last picture is held, clips. The last one is the scene that the demo plays.
VIDEOS = {
    "bed": (4, ["Subject 1/ADL/04", "Subject 1/ADL/01"]),
    "evening": (9, ["Subject 3/ADL/04", "Subject 3/Fall/04"]),
    "bedroom": (1, ["Subject 2/ADL/04", "Subject 2/Fall/06", "Subject 2/ADL/08"]),
    "living-room": (14, ["Subject 1/ADL/08", "Subject 1/Fall/05"]),
}
FALSE_ALARM = "bed"
QUESTIONS = [
    "Did the person get back up?",
    "What happened before the person fell?",
    "How long were they on the floor?",
    "Did anyone fall last night?",
]
ASK_AT = (2, 19)  # before and after the fall


# ---- blur


def soften(image: np.ndarray, box: tuple, sigma: float, pad: float) -> None:
    height, width = image.shape[:2]
    margin = 3 * int(sigma)
    x1, y1, x2, y2 = int(box[0] - pad), int(box[1] - pad), int(box[2] + pad), int(box[3] + pad)
    left, top = max(0, x1 - margin), max(0, y1 - margin)
    right, bottom = min(width, x2 + margin), min(height, y2 + margin)
    if right - left < 4 or bottom - top < 4:
        return
    part = image[top:bottom, left:right]
    mask = np.zeros(part.shape[:2], np.float32)
    mask[max(0, y1 - top) : max(0, y2 - top), max(0, x1 - left) : max(0, x2 - left)] = 1
    mask = cv2.GaussianBlur(mask, (0, 0), 5)[..., None]
    part[:] = (part * (1 - mask) + cv2.GaussianBlur(part, (0, 0), sigma) * mask).astype(np.uint8)


def head(points: np.ndarray, size: float) -> tuple | None:
    face = points.reshape(-1, 3)[:5]
    seen = face[face[:, 2] > 0.3]
    if not len(seen):
        return None
    reach = 0.13 * size
    x, y = seen[:, 0], seen[:, 1]
    return x.min() - reach, y.min() - reach, x.max() + reach, y.max() + reach


def blur(work: Path) -> None:
    from oculyx.core.types import Frame
    from oculyx.perceive.detectors import RFDetrDetector

    detector = RFDetrDetector("pose", 0.2)
    for name, (hold, clips) in VIDEOS.items():
        out = cv2.VideoWriter(str(work / f"{name}.mp4"), cv2.VideoWriter.fourcc(*"mp4v"), 30, (1280, 720))
        image = None
        for clip in clips:
            capture, images, people = cv2.VideoCapture(str(CLIPS / f"{clip}.mp4")), [], []
            while (read := capture.read())[0]:
                images.append(read[1])
                if len(images) % 2 == 0:
                    people.append(people[-1])
                    continue
                found = detector.detect(Frame("demo", 0, 0.0, read[1]))
                people.append(
                    [(d.box, head(d.points, max(d.width, d.height))) for d in found if d.score >= 0.35]
                )
            heads: list = []
            for n, image in enumerate(images):
                near = [p for people_then in people[max(0, n - 2) : n + 3] for p in people_then]
                for box, _ in near[:1] + near[-1:]:
                    soften(image, box, 4, 15)
                heads = [h for _, h in near if h] or heads
                for h in heads:
                    soften(image, h, 13, 4)
                out.write(image)
        for _ in range(hold * 30):
            out.write(image)
        out.release()
        print(name, flush=True)


# ---- record


def call(path: str, method: str = "GET", body: object = None, raw: bool = False):
    data = None if body is None else json.dumps(body).encode()
    headers = {"X-Oculyx": "1", "Content-Type": "application/json"}
    request = urllib.request.Request(API + path, data, headers, method=method)  # noqa: S310 - our own address
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
        return answer.read() if raw else json.loads(answer.read())


def details() -> dict:
    return {i["id"]: call(f"incidents/{i['id']}") for i in call("incidents")}


def watch(name: str, pictures: Path | None = None) -> dict:
    """Watches one video to its end. With `pictures`, also saves the live view and asks the questions."""
    call("monitor", "POST", {"source": f"replay:{name}.mp4", "vlm": True})
    while call("status")["state"] != "watching":
        time.sleep(0.05)
    started, over = time.time(), threading.Event()
    film: dict = {"started": started, "steps": [], "frames": [], "asks": []}

    def shoot(folder: Path) -> None:
        while not over.is_set():
            if jpeg := call("live.jpg", raw=True):
                (folder / f"f{len(film['frames']):04d}.jpg").write_bytes(jpeg)
                film["frames"].append(time.time() - started)
            time.sleep(0.09)

    def ask() -> None:
        for at in ASK_AT:
            time.sleep(max(0.0, started + at - time.time()))
            for q in QUESTIONS:
                answer = call("ask", "POST", {"question": q})
                film["asks"].append({"t": time.time() - started, "question": q, "answer": answer})

    if pictures:
        threading.Thread(target=shoot, args=(pictures,), daemon=True).start()
        threading.Thread(target=ask, daemon=True).start()
    while True:
        status = call("status")
        step = {"t": time.time() - started, "status": status, "alerts": call("alerts"), "details": details()}
        film["steps"].append(step)
        if status["state"] == "idle":
            break
        time.sleep(0.25)
    over.set()
    return film


def record(work: Path) -> None:
    out = work / "recorded"
    out.mkdir(exist_ok=True)
    *before, scene = VIDEOS
    for name in before:
        watch(name)
    for i in call("incidents"):
        if FALSE_ALARM == i["source"].removeprefix("replay of ").removesuffix(".mp4"):
            call(f"incidents/{i['id']}/review", "PUT", {"review": "false_alarm"})
    for a in call("alerts"):
        call(f"alerts/{a['id']}/acknowledge", "POST")
    film = watch(scene, out)
    now = time.time()
    film["activity"] = call(f"activity?start={now - 86400}&end={now}")
    for i in call("incidents"):
        (out / f"{i['id']}.jpg").write_bytes(call(f"incidents/{i['id']}/keyframe", raw=True))
        (out / f"{i['id']}.webm").write_bytes(call(f"incidents/{i['id']}/clip", raw=True))
    (out / "film.json").write_text(json.dumps(film), encoding="utf-8")


# ---- pack


def pack(work: Path) -> None:
    source = work / "recorded"
    film = json.loads((source / "film.json").read_text(encoding="utf-8"))
    MEDIA.mkdir(parents=True, exist_ok=True)
    steps = film["steps"]
    older = list(steps[0]["details"])
    kept, last = [], None
    for s in steps:
        fresh = {k: v for k, v in s["details"].items() if k not in older}
        incidents = [{k: v for k, v in d.items() if k != "timeline"} for d in fresh.values()]
        row = {"incidents": incidents, "alerts": s["alerts"], "details": fresh}
        if row != last:
            kept.append({"t": round(s["t"], 2), **row})
            last = row
    data = {
        "started": film["started"],
        "offset": time.localtime(film["started"]).tm_gmtoff,
        "length": round(steps[-1]["t"], 2),
        "statuses": [{"t": round(s["t"], 2), "status": s["status"]} for s in steps],
        "older": list(steps[0]["details"].values()),
        "steps": kept,
        "activity": film["activity"],
        "asks": film["asks"],
    }
    (MEDIA / "film.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", newline="\n")
    listing = work / "frames.txt"
    ends = [*film["frames"][1:], steps[-1]["t"]]
    rows = [
        f"file 'recorded/f{n:04d}.jpg'\nduration {b - a:.4f}"
        for n, (a, b) in enumerate(zip([0.0, *film["frames"][1:]], ends, strict=True))
    ]
    listing.write_text("\n".join(rows), encoding="utf-8")
    video = ["-an", "-c:v", "libvpx", "-crf", "24", "-b:v", "900k", "-deadline", "good", "-loglevel", "error"]
    shrink = ["-vf", "scale=960:-2"]
    join = ["-f", "concat", "-safe", "0", "-i", str(listing)]
    jobs = [["ffmpeg", "-y", *join, "-vf", "fps=10,scale=960:-2", *video, str(MEDIA / "live.webm")]]
    for i in [*older, *kept[-1]["details"]]:
        jobs.append(
            ["ffmpeg", "-y", "-i", str(source / f"{i}.webm"), *shrink, *video, str(MEDIA / f"{i}.webm")]
        )
        still = cv2.imread(str(source / f"{i}.jpg"))
        cv2.imwrite(
            str(MEDIA / f"{i}.jpg"),
            cv2.resize(still, (960, 540), interpolation=cv2.INTER_AREA),
            [cv2.IMWRITE_JPEG_QUALITY, 82],
        )
    for job in jobs:
        subprocess.run(job, check=True)  # noqa: S603


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("step", choices=["blur", "record", "pack"])
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    {"blur": blur, "record": record, "pack": pack}[args.step](args.work)
