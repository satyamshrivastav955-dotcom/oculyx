"""The monitoring loop: source -> perception -> timeline -> store, with the VLM on its own thread.

Perception never waits for the VLM on a live camera. An incident is stored as `pending` the moment it
is suspected; the worker adds evidence and a verdict when it can. If the VLM is off, broken, full or
unsure, the incident stays, marked `unconfirmed`.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from oculyx.core.interfaces import Reasoner
from oculyx.core.types import EventCandidate, Frame, Track
from oculyx.events.monitor import Incident, Observation, SceneMonitor
from oculyx.memory.store import EventStore, Verification
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.source import CameraSource, FileSource, SourceError

log = logging.getLogger(__name__)

PRE_S, POST_S = 1.5, 0.5  # clip around a candidate; the same window the benchmark measured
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


class EvidenceWorker:
    """Saves evidence and asks the VLM. Every job ends in a stored verdict, whatever fails."""

    def __init__(
        self,
        store: EventStore,
        events_dir: Path,
        make_reasoner: Callable[[], Reasoner] | None,
        notify: Callable[[str], None],
    ) -> None:
        self._store, self._dir, self._make, self._notify = store, events_dir, make_reasoner, notify
        self._jobs: queue.Queue[_Job | None] = queue.Queue(QUEUE_SIZE)
        self._thread = threading.Thread(target=self._loop, name="oculyx-evidence", daemon=True)
        self._thread.start()

    def submit(self, job: _Job, wait: bool) -> None:
        try:
            self._jobs.put(job, block=wait)
        except queue.Full:
            log.warning("evidence queue is full; incident %s kept without a clip", job.incident_id)
            self._store.set_verdict(
                job.incident_id, Verification.UNCONFIRMED, "", "", "too many incidents at once"
            )

    def close(self) -> None:
        """Finish queued work, then stop."""
        self._jobs.put(None)
        self._thread.join()

    def _loop(self) -> None:
        reasoner, problem = None, "vision model is off"
        if self._make is not None:
            try:
                reasoner = self._make()
            except Exception as exc:  # any load failure must leave monitoring running
                log.exception("the vision model could not be loaded")
                problem = f"vision model failed to load: {type(exc).__name__}"
        while (job := self._jobs.get()) is not None:
            try:
                self._evidence(job)
            except Exception:
                log.exception("could not save evidence for incident %s", job.incident_id)
            try:
                self._verdict(job, reasoner, problem)
            except Exception:
                log.exception("could not store a verdict for incident %s", job.incident_id)
        if reasoner is not None:
            reasoner.close()

    def _evidence(self, job: _Job) -> None:
        if not job.clip:
            return
        self._dir.mkdir(parents=True, exist_ok=True)
        key = min(job.clip, key=lambda f: abs(f.ts - job.candidate.ts_detect))
        # imencode + write_bytes: cv2.imwrite fails silently on non-ASCII Windows paths.
        keyframe = f"{job.incident_id}.jpg"
        (self._dir / keyframe).write_bytes(encode_jpeg(key.image))
        clip = f"{job.incident_id}.webm"
        self._store.set_evidence(
            job.incident_id, keyframe, clip if write_video(self._dir / clip, job.clip) else None
        )

    def _verdict(self, job: _Job, reasoner: Reasoner | None, problem: str) -> None:
        verification, description, model, note = Verification.UNCONFIRMED, "", "", problem
        if reasoner is not None and job.clip:
            model = reasoner.name
            try:
                a = reasoner.assess(job.candidate, job.clip)
                description, note = a.description, a.notes
                if a.confirmed is not None:
                    verification = Verification.CONFIRMED if a.confirmed else Verification.REJECTED
            except Exception as exc:
                log.exception("the vision model failed on incident %s", job.incident_id)
                note = f"vision model failed: {type(exc).__name__}"
        # Model output is untrusted text (a sign in view can contain words): stored, never acted on.
        self._store.set_verdict(job.incident_id, verification, description[:500], model, note[:200])
        self._notify(f"[{job.incident_id}] {verification}" + (f": {description}" if description else ""))


def encode_jpeg(image: np.ndarray) -> bytes:
    ok, jpeg = cv2.imencode(".jpg", image)
    if not ok:
        raise RuntimeError("image could not be encoded")
    return jpeg.tobytes()


def draw(frame: Frame, tracks: Sequence[Track], down: set[int]) -> np.ndarray:
    """A copy of the frame with a box per person, red while they are down."""
    image: np.ndarray = frame.image.copy()
    for t in tracks:
        x1, y1, x2, y2 = (round(v) for v in t.detection.box)
        is_down = t.track_id in down
        colour = (0, 0, 255) if is_down else (0, 200, 0)
        cv2.rectangle(image, (x1, y1), (x2, y2), colour, 2)
        label = f"{'DOWN ' if is_down else ''}#{t.track_id} {t.detection.score:.2f}"
        cv2.putText(image, label, (x1, max(12, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
    return image


def write_video(path: Path, frames: Sequence[Frame]) -> bool:
    if len(frames) < 2:
        return False
    fps = (len(frames) - 1) / max(frames[-1].ts - frames[0].ts, 1e-3)
    h, w = frames[0].image.shape[:2]
    # VP8 in WebM: browsers play it, and OpenCV's wheels include the encoder (they lack H.264).
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP80"), fps, (w, h))
    if not out.isOpened():
        return False
    for f in frames:
        out.write(f.image)
    out.release()
    return True


class Annotator:
    """Optional debugging video with boxes. Never written unless asked for: it is raw footage."""

    def __init__(self, path: Path, fps: float) -> None:
        self._path, self._fps, self._out = path, fps, None

    def write(self, image: np.ndarray) -> None:
        if self._out is None:
            h, w = image.shape[:2]
            self._out = cv2.VideoWriter(str(self._path), cv2.VideoWriter_fourcc(*"mp4v"), self._fps, (w, h))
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
    make_reasoner: Callable[[], Reasoner] | None = None,
    *,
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
    Raises SourceError if the source is lost."""
    store.recover()
    session = store.start_session(source.name, source.live, now())
    scene, worker = SceneMonitor(), EvidenceWorker(store, events_dir, make_reasoner, notify)
    annotator = Annotator(annotate, source.target_fps) if annotate else None
    waiting: list[Incident] = []
    watched, beat, count, status, interrupted = 0.0, 0.0, 0, "failed", False

    def record(o: Observation) -> None:
        store.add_observation(session, o.ts, o.kind, o.person, o.text, o.incident_id)
        notify(f"{o.ts:8.1f}s  {o.text}")

    def send(inc: Incident) -> None:
        c = inc.candidate
        clip = pipeline.recent_frames(c.ts_start - PRE_S, c.ts_detect + POST_S)
        worker.submit(_Job(inc.incident_id, c, clip), wait=not source.live)

    frames = source.frames()
    try:
        for frame in frames:
            if max_seconds is not None and frame.ts > max_seconds:
                break
            if stop is not None and stop.is_set():
                interrupted = True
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
            for inc in [i for i in waiting if frame.ts >= i.candidate.ts_detect + POST_S]:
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
        status = "stopped" if source.live or interrupted or max_seconds is not None else "complete"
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
        if status == "complete" and source.ended == "truncated":
            status = "truncated"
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
