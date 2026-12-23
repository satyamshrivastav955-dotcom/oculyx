"""Runs one monitor in the background for the dashboard, keeps it running, and reports how it is doing."""

from __future__ import annotations

import logging
import shutil
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import psutil

from oculyx.alerts.policy import Alert, Kind, clock
from oculyx.api.server import BadSource, MonitorBusy
from oculyx.app.health import Health
from oculyx.app.run import BUFFER_S, draw, encode_jpeg, load_vision, monitor
from oculyx.core.config import OculyxConfig
from oculyx.core.interfaces import Detector, Reasoner
from oculyx.core.power import awake
from oculyx.core.shared import Shared
from oculyx.core.types import Frame, Track
from oculyx.memory.store import EventStore
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.source import CameraSource, FileSource, ReplaySource, SourceError, open_source
from oculyx.perceive.tracking import IoUTracker
from oculyx.perceive.view import view_problem

log = logging.getLogger(__name__)
NUMBERS_EVERY_S = 2.0
FIRST_WAIT_S, MAX_WAIT_S = 2.0, 60.0  # pause before trying a lost camera again, doubling
STEADY_S = 60.0  # a run this long was working, so the pauses start small again
NO_PICTURE_S = 10.0
POOR_VIEW_S = 10.0  # shorter than this is a flickering light, or someone close to the lens
SLOW_FPS, SLOW_S = 3.0, 30.0  # with fewer pictures a second, falls are missed (BENCHMARKS.md)
LOW_BATTERY = 20  # percent
LOW_DISK_BYTES = 500_000_000


class MonitorService:
    """States: idle -> loading (models) -> connecting -> watching -> stopping -> idle.

    A live camera is watched until someone stops it: if it is lost, or anything fails, the state is
    `reconnecting` and it is tried again after a pause. A video is played once. The models are kept between
    runs, because loading them takes much longer than using them."""

    def __init__(
        self,
        store: EventStore,
        evidence_dir: Path,
        detector: Shared[Detector],
        reasoner: Shared[Reasoner] | None,
        cfg: OculyxConfig,
        raise_alert: Callable[[Alert], object] = lambda _: None,
    ) -> None:
        self._store, self._evidence, self._cfg = store, evidence_dir, cfg
        self._detector, self._reasoner = detector, reasoner
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._closing = threading.Event()
        self._latest: tuple[Frame, Sequence[Track], set[int]] | None = None
        self._last_frame = 0.0
        self._pipeline: PerceivePipeline | None = None
        self._numbers_due = 0.0
        self._live = False
        self._state: dict[str, Any] = {"state": "idle", "source": "", "vlm": False, "error": ""}
        self._numbers: dict[str, Any] = {}
        self._health = Health(raise_alert)
        self._checker = threading.Thread(target=self._check_loop, name="oculyx-health", daemon=True)
        self._checker.start()

    # ---- control

    def start(self, source: str, vlm: bool) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                if self._state["state"] != "idle":
                    raise MonitorBusy("already watching; stop it first")
                self._thread.join()  # it has finished, and is only a moment from its end
            try:
                opened = self._open(source)
            except SourceError as exc:
                raise BadSource(str(exc)) from exc
            self._stop.clear()
            self._latest, self._numbers, self._live = None, {}, opened.live
            self._last_frame = time.monotonic()
            vlm = vlm and self._reasoner is not None
            self._state = {"state": "loading", "source": opened.name, "vlm": vlm, "error": ""}
            self._thread = threading.Thread(target=self._run, args=(source, vlm), name="oculyx-run")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._state["state"] != "idle":
                self._state = {**self._state, "state": "stopping"}

    def close(self) -> None:
        """Stop and wait, so an incident in progress is saved."""
        self.stop()
        self._closing.set()
        if self._thread is not None:
            self._thread.join()
        self._checker.join()
        self._detector.close()
        if self._reasoner is not None:
            self._reasoner.close()

    # ---- what the dashboard asks for

    def status(self) -> dict[str, Any]:
        memory = psutil.virtual_memory()
        return {
            **self._state,
            **self._numbers,
            "problems": [{"kind": p.kind, "text": p.text, "since": p.since} for p in self._health.problems()],
            "vision": self._reasoner.state if self._reasoner else "off",
            "push": self._cfg.alerts.push,
            "confirm_from": self._cfg.vision.confirm_from,
            "reject_below": self._cfg.vision.reject_below,
            "ram_used_mb": (memory.total - memory.available) >> 20,
            "ram_total_mb": memory.total >> 20,
            **_gpu(),
        }

    def matches(self, question: str, texts: Sequence[str]) -> list[float] | None:
        """How well each description fits, or None if the vision model is not there to say. It is not loaded
        for a question: that takes much longer than anyone waits for an answer."""
        if self._reasoner is None or self._reasoner.state != "ready":
            return None
        try:
            return self._reasoner.get().matches(question, texts)
        except Exception:
            log.exception("the vision model could not search")
            return None

    def live_jpeg(self) -> bytes | None:
        latest = self._latest
        # Drawn and encoded only when someone is looking. Live frames are never written to disk.
        return encode_jpeg(draw(*latest)) if latest else None

    # ---- the monitoring thread

    def _open(self, spec: str) -> FileSource | CameraSource:
        return open_source(spec, target_fps=self._cfg.camera.fps, max_side=self._cfg.camera.max_side)

    def _run(self, spec: str, vlm: bool) -> None:
        with awake(self._live):  # also while a lost camera is waited for
            self._keep_watching(spec, vlm)

    def _keep_watching(self, spec: str, vlm: bool) -> None:
        wait, error = FIRST_WAIT_S, ""
        try:
            while True:
                began = time.monotonic()
                error = self._watch(spec, vlm)
                if self._stop.is_set() or not self._live or not error:
                    break
                if time.monotonic() - began > STEADY_S:
                    wait = FIRST_WAIT_S
                self._state = {**self._state, "state": "reconnecting", "error": error}
                if self._stop.wait(wait):
                    break
                wait = min(2 * wait, MAX_WAIT_S)
        finally:
            self._latest = None
            self._health.clear()
            with self._lock:  # a stop at this very moment must not overwrite it
                self._state = {**self._state, "state": "idle", "error": "" if self._stop.is_set() else error}

    def _watch(self, spec: str, vlm: bool) -> str:
        """One run. Returns what went wrong, or an empty string."""
        try:
            source = self._open(spec)
            if isinstance(source, (CameraSource, ReplaySource)):
                source.sleep = self._stop.wait  # Stop must not wait for a pause to end
            detector = self._detector.get()
            if vlm:
                load_vision(self._reasoner)
            if self._stop.is_set():
                return ""
            if self._state["state"] == "loading":
                self._state = {**self._state, "state": "connecting"}
            self._numbers_due = 0.0
            self._pipeline = PerceivePipeline(detector, IoUTracker(), [FallRule()], buffer_s=BUFFER_S)
            monitor(
                source,
                self._pipeline,
                self._store,
                self._evidence,
                self._reasoner if vlm else None,
                vision=self._cfg.vision,
                notify=log.debug,
                stop=self._stop,
                on_frame=self._on_frame,
                on_finishing=self._finishing,
            )
        except (SourceError, FileNotFoundError, ImportError) as exc:
            log.warning("monitoring ended: %s", exc)
            return str(exc)
        except Exception as exc:
            log.exception("monitoring failed")
            text = f"Monitoring failed ({type(exc).__name__}); details are in the log file."
            if self._live:
                self._health.report(Kind.MONITOR_FAILED, text)
            return text
        return ""

    def _on_frame(self, frame: Frame, tracks: Sequence[Track], down: set[int]) -> None:
        if self._latest is None and not self._stop.is_set():
            self._state = {**self._state, "state": "watching", "error": ""}
            self._health.report(Kind.MONITOR_FAILED, None)
        self._latest, self._last_frame = (frame, tracks, down), time.monotonic()
        if frame.ts >= self._numbers_due:
            self._numbers_due = frame.ts + NUMBERS_EVERY_S
            self._count(frame.ts)

    def _count(self, watched_s: float) -> None:
        if self._pipeline:
            s = self._pipeline.stats
            self._numbers = {
                "watched_s": round(watched_s, 1),
                "frames": s.frames,
                "fps": round(s.recent_fps(), 1),
                "frame_ms_p50": round(s.percentile_ms(0.5), 1),
                "frame_ms_p95": round(s.percentile_ms(0.95), 1),
            }

    def _finishing(self) -> None:
        if self._latest:
            self._count(self._latest[0].ts)
        self._latest = None  # a frozen last frame would look like a live picture
        self._state = {**self._state, "state": "stopping"}

    # ---- the health thread

    def _check_loop(self) -> None:
        while not self._closing.wait(1.0):
            try:
                self.check()
            except Exception:
                log.exception("health check failed")

    def check(self) -> None:
        if not self._live or self._state["state"] not in ("watching", "reconnecting"):
            self._health.clear()
            return
        silent = time.monotonic() - self._last_frame
        last = time.time() - silent
        lost = silent > NO_PICTURE_S
        self._health.report(
            Kind.CAMERA_LOST, f"No picture from the camera since {clock(last)}." if lost else None, began=last
        )
        latest = None if lost else self._latest
        self._health.report(
            Kind.POOR_VIEW, view_problem(latest[0].image) if latest else None, after_s=POOR_VIEW_S
        )
        fps = self._numbers.get("fps", SLOW_FPS) if latest else SLOW_FPS
        self._health.report(
            Kind.TOO_SLOW,
            f"Only {fps} pictures a second are checked, and with fewer than {SLOW_FPS:.0f} falls are missed. "
            "Close other programs, or use a faster computer."
            if fps < SLOW_FPS
            else None,
            after_s=SLOW_S,
        )
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        low = battery is not None and not battery.power_plugged and battery.percent < LOW_BATTERY
        self._health.report(
            Kind.LOW_BATTERY,
            "The computer is running on battery and will stop watching when it is empty." if low else None,
        )
        full = shutil.disk_usage(self._evidence.parent).free < LOW_DISK_BYTES
        self._health.report(
            Kind.LOW_DISK, "There is almost no disk space left to save incidents." if full else None
        )


def _gpu() -> dict[str, Any]:
    torch = sys.modules.get("torch")  # never import it just to answer a status request
    try:
        if torch is None or not torch.cuda.is_initialized():
            return {}
        free, total = torch.cuda.mem_get_info()
        return {"gpu_used_mb": (total - free) >> 20, "gpu_total_mb": total >> 20}
    except Exception:
        log.debug("GPU memory unavailable", exc_info=True)
        return {}
