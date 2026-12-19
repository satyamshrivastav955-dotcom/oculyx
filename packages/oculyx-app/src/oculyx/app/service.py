"""Runs one monitor in the background for the dashboard, and reports how it is doing."""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import psutil

from oculyx.api.server import MonitorBusy
from oculyx.app.run import BUFFER_S, draw, encode_jpeg, monitor
from oculyx.core.interfaces import Detector, Reasoner
from oculyx.core.types import Frame, Track
from oculyx.memory.store import EventStore
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.source import CameraSource, SourceError, open_source, redact
from oculyx.perceive.tracking import IoUTracker

log = logging.getLogger(__name__)
STATS_EVERY = 20  # frames


class MonitorService:
    """States: idle -> loading -> watching -> stopping -> idle. A failure returns to idle with `error`
    set. The detector is kept between runs because loading it takes most of a minute."""

    def __init__(
        self,
        store: EventStore,
        evidence_dir: Path,
        make_detector: Callable[[], Detector],
        make_reasoner: Callable[[], Reasoner],
        source_options: dict[str, Any] | None = None,
    ) -> None:
        self._store, self._evidence = store, evidence_dir
        self._make_detector, self._make_reasoner = make_detector, make_reasoner
        self._options = source_options or {}
        self._detector: Detector | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._latest: tuple[Frame, Sequence[Track], set[int]] | None = None
        self._pipeline: PerceivePipeline | None = None
        self._state: dict[str, Any] = {"state": "idle", "source": "", "vlm": False, "error": ""}
        self._numbers: dict[str, Any] = {}

    def start(self, source: str, vlm: bool) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise MonitorBusy("already watching; stop it first")
            self._stop.clear()
            self._latest, self._numbers = None, {}
            self._state = {"state": "loading", "source": redact(source), "vlm": vlm, "error": ""}
            self._thread = threading.Thread(target=self._run, args=(source, vlm), name="oculyx-monitor")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._state = {**self._state, "state": "stopping"}

    def close(self) -> None:
        """Stop and wait, so an incident in progress is saved."""
        self.stop()
        if self._thread is not None:
            self._thread.join()
        if self._detector is not None:
            self._detector.close()

    def status(self) -> dict[str, Any]:
        memory = psutil.virtual_memory()
        return {
            **self._state,
            **self._numbers,
            "ram_used_mb": (memory.total - memory.available) >> 20,
            "ram_total_mb": memory.total >> 20,
            **_gpu(),
        }

    def live_jpeg(self) -> bytes | None:
        latest = self._latest
        # Drawn and encoded only when someone is looking. Live frames are never written to disk.
        return encode_jpeg(draw(*latest)) if latest else None

    def _on_frame(self, frame: Frame, tracks: Sequence[Track], down: set[int]) -> None:
        if self._latest is None and not self._stop.is_set():
            self._state = {**self._state, "state": "watching"}
        self._latest = (frame, tracks, down)
        s = self._pipeline.stats if self._pipeline else None
        if s and (s.frames % STATS_EVERY == 0 or s.frames == 1):
            self._numbers = {
                "watched_s": round(frame.ts, 1),
                "frames": s.frames,
                "frame_ms_p50": round(s.percentile_ms(0.5), 1),
                "frame_ms_p95": round(s.percentile_ms(0.95), 1),
            }

    def _finishing(self) -> None:
        self._latest = None  # a frozen last frame would look like a live picture
        self._state = {**self._state, "state": "stopping"}

    def _run(self, spec: str, vlm: bool) -> None:
        error = ""
        try:
            source = open_source(spec, **self._options)
            if isinstance(source, CameraSource):
                source.sleep = self._stop.wait  # Stop must not wait for a reconnect attempt
            if self._detector is None:
                self._detector = self._make_detector()
            if not self._stop.is_set():
                self._pipeline = PerceivePipeline(
                    self._detector, IoUTracker(), [FallRule()], buffer_s=BUFFER_S
                )
                monitor(
                    source,
                    self._pipeline,
                    self._store,
                    self._evidence,
                    self._make_reasoner if vlm else None,
                    notify=log.info,
                    stop=self._stop,
                    on_frame=self._on_frame,
                    on_finishing=self._finishing,
                )
        except (SourceError, FileNotFoundError, ImportError) as exc:
            error = "" if self._stop.is_set() else str(exc)
        except Exception as exc:
            log.exception("monitoring failed")
            error = f"monitoring failed: {type(exc).__name__} (see the terminal)"
        finally:
            self._latest = None
            self._state = {**self._state, "state": "idle", "error": error}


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


def wait_idle(service: MonitorService, timeout_s: float) -> bool:
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if service.status()["state"] == "idle":
            return True
        time.sleep(0.02)
    return False
