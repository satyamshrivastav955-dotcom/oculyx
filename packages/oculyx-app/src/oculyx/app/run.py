"""The monitoring loop: source -> perception -> timeline -> store, with the VLM on its own thread.

Perception never waits for the VLM on a live camera. An incident is stored as `pending` the moment it
is suspected; the worker adds a picture, a verdict, the clip and a description, each saved as soon as it is
known. The clip takes seconds to encode, so the verdict, which the alert waits for, comes before it. If the
VLM is off, broken, full or unsure, the incident stays, marked `unconfirmed`.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from oculyx.core.config import VisionConfig
from oculyx.core.interfaces import Reasoner
from oculyx.core.shared import Shared
from oculyx.core.types import EventCandidate, Frame, Track
from oculyx.events.monitor import Incident, Observation, SceneMonitor
from oculyx.memory.store import EventStore, Verification
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.source import CameraSource, FileSource, SourceError

log = logging.getLogger(__name__)

BUFFER_S = 8.0
HEARTBEAT_S = 5.0
QUEUE_SIZE = 4


@dataclass(frozen=True)
class RunReport:
    session_id: int
    ended: str
    watched_s: float
    frames: int
    incidents: int
    reconnects: int
    frame_ms_p50: float
    frame_ms_p95: float


@dataclass(frozen=True)
class _Job:
    incident_id: str
    candidate: EventCandidate
    clip: list[Frame]


def load_vision(reasoner: Shared[Reasoner] | None) -> tuple[Reasoner | None, str]:
    """The vision model, or why there is none. Call it before watching: while it loads, about 20 s, only
    3 pictures a second are analysed and a fall can be missed. A failed load is tried again per incident."""
    if reasoner is None:
        return None, "vision model is off"
    try:
        return reasoner.get(), ""
    except Exception as exc:  # whatever went wrong, monitoring must go on
        log.exception("the vision model could not be loaded")
        return None, f"vision model failed to load: {type(exc).__name__}"


class EvidenceWorker:
    """Saves evidence and asks the VLM. Every job ends in a stored verdict, whatever fails."""

    def __init__(
        self,
        store: EventStore,
        events_dir: Path,
        reasoner: Shared[Reasoner] | None,
        vision: VisionConfig,
        notify: Callable[[str], None],
    ) -> None:
        self._store, self._dir, self._reasoner, self._notify = store, events_dir, reasoner, notify
        self._vision = vision
        self._jobs: queue.Queue[_Job | None] = queue.Queue(QUEUE_SIZE)
        self._thread = threading.Thread(target=self._loop, name="oculyx-evidence", daemon=True)
        self._thread.start()

    def submit(self, job: _Job, wait: bool) -> None:
        try:
            self._jobs.put(job, block=wait)
        except queue.Full:
            log.warning("evidence queue is full; incident %s kept without a clip", job.incident_id)
            self._store.set_verdict(
                job.incident_id, Verification.UNCONFIRMED, note="too many incidents at once"
            )

    def close(self) -> None:
        """Finish queued work, then stop."""
        self._jobs.put(None)
        self._thread.join()

    def _loop(self) -> None:
        while (job := self._jobs.get()) is not None:
            answered = None
            if job.clip:
                self._try("the picture", self._save_picture, job)
            try:
                answered = self._judge(job)
            except Exception:
                log.exception("the check of incident %s ended early", job.incident_id)
            if job.clip:
                self._try("the clip", self._save_clip, job)
            if answered is not None:
                self._try("the description", self._describe, job, answered)

    def _try(self, what: str, step: Callable[..., None], job: _Job, *more: Any) -> None:
        try:
            step(job, *more)
        except Exception:
            log.exception("could not save %s of incident %s", what, job.incident_id)

    def _save_picture(self, job: _Job) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        key = min(job.clip, key=lambda f: abs(f.ts - job.candidate.ts_detect))
        # imencode + write_bytes: cv2.imwrite fails silently on non-ASCII Windows paths.
        path = self._dir / f"{job.incident_id}.jpg"
        path.write_bytes(encode_jpeg(key.image))
        self._keep(path, job, keyframe=path.name)

    def _save_clip(self, job: _Job) -> None:
        path = self._dir / f"{job.incident_id}.webm"
        if write_video(path, job.clip):
            self._keep(path, job, clip=path.name)

    def _keep(self, path: Path, job: _Job, **name: str) -> None:
        if not self._store.set_evidence(job.incident_id, **name):
            path.unlink()  # the incident was deleted while its file was being written

    def _judge(self, job: _Job) -> Reasoner | None:
        """Store a verdict. Returns the reasoner if it answered, so that it can go on to describe."""
        reasoner, note = load_vision(self._reasoner)
        verification, model, probability = Verification.UNCONFIRMED, "", None
        if reasoner is not None and job.clip:
            model = reasoner.name
            try:
                a = reasoner.assess(job.candidate, job.clip)
                probability, note = a.probability, a.note
                verification = Verification(self._vision.judge(probability))
                if verification is Verification.UNCONFIRMED and not note:
                    note = "the vision model was not sure"
            except Exception as exc:
                log.exception("the vision model failed on incident %s", job.incident_id)
                reasoner, note = None, f"vision model failed: {type(exc).__name__}"
        self._store.set_verdict(
            job.incident_id, verification, model=model, note=note[:200], probability=probability
        )
        self._notify(f"[{job.incident_id}] {verification}")
        return reasoner if probability is not None and self._vision.describe else None

    def _describe(self, job: _Job, reasoner: Reasoner) -> None:
        # Untrusted text (a sign in view can contain words): stored and shown, never acted on.
        description = reasoner.describe(job.clip)[:500]
        self._store.set_description(job.incident_id, description)
        self._notify(f"[{job.incident_id}] {description}")


def encode_jpeg(image: np.ndarray) -> bytes:
    ok, jpeg = cv2.imencode(".jpg", image)
    if not ok:
        raise RuntimeError("image could not be encoded")
    return jpeg.tobytes()


WATCHED_BGR, DOWN_BGR = (31, 191, 255), (45, 64, 229)  # the dashboard's yellow and red


def draw(frame: Frame, tracks: Sequence[Track], down: set[int]) -> np.ndarray:
    """A copy of the frame with corner marks around each person, and a full red box while they are down."""
    image: np.ndarray = frame.image.copy()
    height, width = image.shape[:2]
    line = max(2, round(height / 240))
    for t in tracks:
        x1, y1, x2, y2 = (round(v) for v in t.detection.box)
        x1, y1, x2, y2 = max(x1, 0), max(y1, 0), min(x2, width - 1), min(y2, height - 1)
        if t.track_id not in down:
            arm = max(4, min(x2 - x1, y2 - y1) // 5)
            for x, y, dx, dy in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
                corner = np.array([(x + dx * arm, y), (x, y), (x, y + dy * arm)], np.int32)
                cv2.polylines(image, [corner], False, WATCHED_BGR, line, cv2.LINE_AA)
            continue
        cv2.rectangle(image, (x1, y1), (x2, y2), DOWN_BGR, line, cv2.LINE_AA)
        scale = height / 700
        (w, h), _ = cv2.getTextSize("Down", cv2.FONT_HERSHEY_SIMPLEX, scale, line)
        top = max(y1 - 2 * h, 0)
        cv2.rectangle(image, (x1, top), (x1 + w + h, top + 2 * h), DOWN_BGR, cv2.FILLED)
        at = (x1 + h // 2, top + h + h // 2)
        cv2.putText(image, "Down", at, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), line, cv2.LINE_AA)
    return image


def write_video(path: Path, frames: Sequence[Frame]) -> bool:
    if len(frames) < 2:
        return False
    fps = (len(frames) - 1) / max(frames[-1].ts - frames[0].ts, 1e-3)
    h, w = frames[0].image.shape[:2]
    # VP8 in WebM: browsers play it, and OpenCV's wheels include the encoder (they lack H.264).
    out = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"VP80"), fps, (w, h))
    if not out.isOpened():
        return False
    for f in frames:
        out.write(f.image)
    out.release()
    return True


class Annotator:
    """Optional debugging video with boxes. Never written unless asked for: it is raw footage."""

    def __init__(self, path: Path, fps: float) -> None:
        self._path, self._fps = path, fps
        self._out: cv2.VideoWriter | None = None

    def write(self, image: np.ndarray) -> None:
        if self._out is None:
            h, w = image.shape[:2]
            self._out = cv2.VideoWriter(str(self._path), cv2.VideoWriter.fourcc(*"mp4v"), self._fps, (w, h))
            if not self._out.isOpened():
                raise SourceError(f"cannot write {self._path}")
        self._out.write(image)

    def close(self) -> None:
        if self._out is not None:
            self._out.release()


def monitor(
    source: FileSource | CameraSource,
    pipeline: PerceivePipeline,
    store: EventStore,
    events_dir: Path,
    reasoner: Shared[Reasoner] | None = None,
    *,
    vision: VisionConfig | None = None,
    max_seconds: float | None = None,
    annotate: Path | None = None,
    notify: Callable[[str], None] = print,
    now: Callable[[], float] = time.time,
    stop: threading.Event | None = None,
    on_frame: Callable[[Frame, Sequence[Track], set[int]], None] | None = None,
    on_finishing: Callable[[], None] | None = None,
) -> RunReport:
    """Watch `source` until it ends, `max_seconds` pass, `stop` is set or Ctrl+C.

    `on_finishing` is called when no more frames will come but evidence may still be processed.
    The caller loads both models first, and closes them.
    Raises SourceError if the source cannot be opened or is lost."""
    store.recover()
    frames = source.frames()
    first = next(frames, None)
    if first is None:
        raise SourceError(f"no pictures from {source.name}")
    # A session begins with its first picture: connecting can take seconds, and can fail.
    session = store.start_session(source.name, source.live, now() - first.ts)

    def dismissed(incident_id: str) -> bool:
        incident = store.incident(incident_id)
        return incident is None or incident.dismissed  # by the vision model or by a person, or deleted

    scene = SceneMonitor(dismissed=dismissed)
    worker = EvidenceWorker(store, events_dir, reasoner, vision or VisionConfig(), notify)
    annotator = Annotator(annotate, source.target_fps) if annotate else None
    waiting: list[Incident] = []
    watched, beat, count, status = 0.0, 0.0, 0, "failed"

    def record(o: Observation) -> None:
        store.add_observation(session, o.ts, o.kind, o.person, o.text, o.incident_id)
        notify(f"{o.ts:8.1f}s  {o.text}")

    def send(inc: Incident) -> None:
        clip = pipeline.recent_frames(*inc.candidate.clip_span)
        worker.submit(_Job(inc.incident_id, inc.candidate, clip), wait=not source.live)

    try:
        for frame in chain([first], frames):
            if max_seconds is not None and frame.ts > max_seconds:
                break
            if stop is not None and stop.is_set():
                break
            watched = frame.ts
            candidates = pipeline.process(frame)
            update = scene.update(frame.ts, pipeline.tracks, candidates)
            for inc in update.opened:
                c = inc.candidate
                store.add_incident(
                    session,
                    inc.incident_id,
                    kind=c.kind,
                    person=inc.person,
                    ts_start=c.ts_start,
                    ts_detect=c.ts_detect,
                    rule_score=c.confidence,
                )
                waiting.append(inc)
                count += 1
            for o in update.observations:
                record(o)
            for inc in update.changed:
                store.set_outcome(inc.incident_id, inc.outcome, inc.outcome_ts, inc.last_seen_ts)
            # Let the clip run slightly past the trigger before cutting it from the buffer.
            for inc in [i for i in waiting if frame.ts >= i.candidate.clip_span[1]]:
                waiting.remove(inc)
                send(inc)
            if frame.ts - beat >= HEARTBEAT_S:
                beat = frame.ts
                store.heartbeat(session, watched)
                for inc in scene.open_incidents():
                    store.set_outcome(inc.incident_id, inc.outcome, inc.outcome_ts, inc.last_seen_ts)
            if annotator:
                annotator.write(draw(frame, pipeline.tracks, scene.tracks_down()))
            if on_frame:
                on_frame(frame, pipeline.tracks, scene.tracks_down())
        status = source.ended if source.ended in ("complete", "truncated") else "stopped"
    except KeyboardInterrupt:
        status = "stopped"
        notify("Stopping; finishing saved incidents...")
    except SourceError:
        status = "source lost"
        raise
    finally:
        frames.close()
        if on_finishing:
            on_finishing()
        for inc in waiting:
            send(inc)
        for inc in scene.open_incidents():
            store.set_outcome(inc.incident_id, inc.outcome, inc.outcome_ts, inc.last_seen_ts)
        if annotator:
            annotator.close()
        worker.close()
        store.heartbeat(session, watched, status)
    s = pipeline.stats
    return RunReport(
        session,
        status,
        watched,
        s.frames,
        count,
        source.reconnects,
        round(s.percentile_ms(0.5), 1),
        round(s.percentile_ms(0.95), 1),
    )
