"""The `oculyx` command."""

from __future__ import annotations

import argparse
import signal
import socket
import sys
import time
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from oculyx.alerts.manager import AlertManager
from oculyx.alerts.push import DeliveryError, HttpSender
from oculyx.app.doctor import doctor
from oculyx.app.retention import retention
from oculyx.app.run import BUFFER_S, load_vision, monitor
from oculyx.core.config import ApiConfig, OculyxConfig, load_config
from oculyx.core.interfaces import Detector, Reasoner
from oculyx.core.logs import setup_logging
from oculyx.core.power import awake, full_speed
from oculyx.core.shared import Shared
from oculyx.memory.ask import ask, summary
from oculyx.memory.lock import AlreadyMonitoring, monitor_lock
from oculyx.memory.migrate import upgrade
from oculyx.memory.store import EventStore, SchemaError
from oculyx.memory.when import stamp
from oculyx.perceive.source import SourceError, open_source


@dataclass(frozen=True)
class Paths:
    events: Path
    db: Path
    evidence: Path
    logs: Path

    @classmethod
    def of(cls, cfg: OculyxConfig) -> Paths:
        events = cfg.storage.data_dir / "events"
        return cls(events, events / "oculyx.db", events / "evidence", cfg.storage.data_dir / "logs")


def _detector(cfg: OculyxConfig) -> Shared[Detector]:
    def make() -> Detector:
        from oculyx.perceive.detectors import RFDetrDetector

        d = cfg.detector
        return RFDetrDetector(d.size, d.threshold, weights_dir=cfg.storage.models / "rfdetr", device=d.device)

    return Shared(make)


def _reasoner(cfg: OculyxConfig) -> Shared[Reasoner] | None:
    if not cfg.vision.enabled:
        return None

    def make() -> Reasoner:
        from oculyx.reason.transformers_reasoner import TransformersReasoner
        from oculyx.reason.views import ViewConfig

        view = ViewConfig(frames=cfg.vision.frames)
        return TransformersReasoner(cfg.storage.models / "qwen3-vl-2b-hf", cfg.vision.precision, view)

    return Shared(make)


@contextmanager
def _stop_signals() -> Iterator[None]:
    """`kill`, a service manager and Ctrl+Break work like Ctrl+C: an incident in progress is finished."""
    numbers = [getattr(signal, name) for name in ("SIGTERM", "SIGBREAK") if hasattr(signal, name)]
    before = {n: signal.signal(n, signal.default_int_handler) for n in numbers}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


@contextmanager
def _monitoring(cfg: OculyxConfig) -> Iterator[tuple[EventStore, AlertManager]]:
    """The store and running alerts, for the one process that may monitor."""
    paths = Paths.of(cfg)
    setup_logging(paths.logs)
    full_speed()
    with _stop_signals(), monitor_lock(paths.events):
        store = EventStore(paths.db)
        try:
            store.recover()
            sender = HttpSender(cfg.alerts) if cfg.alerts.push != "off" else None
            alerts = AlertManager(store, cfg.alerts, paths.evidence, sender)
            with retention(store, paths.evidence, cfg.storage.retention_days):
                alerts.start()
                try:
                    yield store, alerts
                finally:
                    alerts.close()
        finally:
            store.close()


class PortTaken(RuntimeError):
    pass


def _listen(api: ApiConfig) -> socket.socket:
    """Taken before anything starts: the browser would otherwise be sent to whatever else answers there."""
    try:
        family = socket.AF_INET6 if ":" in api.host else socket.AF_INET
        return socket.create_server((api.host, api.port), family=family)
    except OSError as exc:
        raise PortTaken(
            f"the dashboard cannot use {api.host}:{api.port}, probably because another program does. Set "
            f"another number as `port` under [api] in oculyx.toml. The system says: {exc.strerror}"
        ) from exc


def _serve(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    import uvicorn

    from oculyx.api.server import STATIC, BadSource, create_app
    from oculyx.app.service import MonitorService

    if not (STATIC / "index.html").exists():
        print(
            "The dashboard is not built. In apps/dashboard run: npm ci, then npm run build", file=sys.stderr
        )
        return 1
    evidence = Paths.of(cfg).evidence
    with _monitoring(cfg) as (store, alerts), _listen(cfg.api) as listening:
        service = MonitorService(store, evidence, _detector(cfg), _reasoner(cfg), cfg, alerts.raise_alert)
        app = create_app(store, service, evidence, cfg.api, send_test_alert=alerts.test)
        server = uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=3)
        try:
            if source := args.source or cfg.camera.source:
                service.start(source, cfg.vision.enabled)
            print(f"Oculyx dashboard: http://{cfg.api.host}:{cfg.api.port}  (Ctrl+C stops it)")
            with suppress(KeyboardInterrupt):
                uvicorn.Server(server).run(sockets=[listening])
            return 0
        except BadSource as exc:
            raise SourceError(str(exc)) from exc
        finally:
            service.close()


def _run(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    from oculyx.perceive.pipeline import PerceivePipeline
    from oculyx.perceive.rules.fall import FallRule
    from oculyx.perceive.tracking import IoUTracker

    source = open_source(args.source, target_fps=cfg.camera.fps, max_side=cfg.camera.max_side)
    detector, reasoner = _detector(cfg), None if args.no_vlm else _reasoner(cfg)
    with _monitoring(cfg) as (store, _):
        try:
            print("Loading the models (this can take a minute)...")
            pipeline = PerceivePipeline(detector.get(), IoUTracker(), [FallRule()], buffer_s=BUFFER_S)
            _, why = load_vision(reasoner)
            if why:
                print(f"Falls will stay unconfirmed: {why}.")
            print(f"Watching {source.name}. Press Ctrl+C to stop.")
            with awake(source.live):
                report = monitor(
                    source,
                    pipeline,
                    store,
                    Paths.of(cfg).evidence,
                    reasoner,
                    vision=cfg.vision,
                    max_seconds=args.seconds,
                    annotate=args.annotate,
                )
        finally:
            detector.close()
            if reasoner is not None:
                reasoner.close()
        print(
            f"\n{report.ended}: {report.watched_s:.1f} s watched, {report.frames} frames, "
            f"{report.incidents} possible fall(s), {report.reconnects} reconnect(s); "
            f"{report.frame_ms_p50} ms per frame (p95 {report.frame_ms_p95})."
        )
        for r in reversed(store.incidents(session_id=report.session_id)):
            print(f"- {summary(store, r)}")
    return 0


def _ask(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    paths = Paths.of(cfg)
    if not paths.db.exists():
        print("Nothing has been monitored yet. Start with: oculyx run --source <video or 0>")
        return 0
    store = EventStore(paths.db)
    try:
        answer = ask(store, " ".join(args.question), time.time())
        print(answer.text)
        for r in answer.incidents:
            for name in (r.keyframe, r.clip):
                if name:
                    print(f"  {stamp(store.session(r.session_id), r.ts_start)}: {paths.evidence / name}")
        return 0
    finally:
        store.close()


def _db(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    paths = Paths.of(cfg)
    if not paths.db.exists():
        print("There is no event store yet, so there is nothing to upgrade.")
        return 0
    with monitor_lock(paths.events):
        backup = upgrade(paths.db)
    print(f"Upgraded. The old version is kept at {backup}" if backup else "The event store is up to date.")
    return 0


def _alerts(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    from oculyx.alerts.policy import Kind
    from oculyx.core.types import Severity
    from oculyx.memory.store import AlertRow

    if cfg.alerts.push == "off":
        print("No phone is set up: alerts appear on the dashboard only. See the [alerts] settings.")
        return 1
    test = AlertRow(
        0, None, Kind.TEST, Severity.INFO, "Test alert", "Oculyx alerts reach this device.", time.time(),
        "queued", 0, "", None,
    )  # fmt: skip
    HttpSender(cfg.alerts).send(test, None)
    print("Sent. Check that it arrived.")
    return 0


def _doctor(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    return doctor(cfg, args.json)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oculyx", description="Private, local fall monitoring.")
    parser.add_argument("--config", type=Path, help="settings file (default: oculyx.toml here, if any)")
    sub = parser.add_subparsers(dest="command", required=True)
    source = "webcam number (0), rtsp:// address, video file, or replay:<video> to play one as a camera"
    serve = sub.add_parser("serve", help="open the dashboard on this computer")
    serve.add_argument("--source", help=f"start watching at once: {source}")
    run = sub.add_parser("run", help="watch without the dashboard")
    run.add_argument("--source", required=True, help=source)
    run.add_argument("--seconds", type=float, help="stop after this many seconds")
    run.add_argument("--no-vlm", action="store_true", help="skip the vision model; falls stay unconfirmed")
    run.add_argument("--annotate", type=Path, help="also save a video with boxes (this keeps raw footage)")
    q = sub.add_parser("ask", help='ask about saved incidents, e.g. oculyx ask "did anyone fall today?"')
    q.add_argument("question", nargs="+")
    db = sub.add_parser("db", help="look after the event store")
    db.add_argument("action", choices=["upgrade"], help="upgrade: back it up and update its format")
    al = sub.add_parser("alerts", help="check alert delivery")
    al.add_argument("action", choices=["test"], help="test: send one test alert to your phone")
    doc = sub.add_parser("doctor", help="check that this computer can run Oculyx and nothing is missing")
    doc.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    commands = {
        "run": _run, "serve": _serve, "ask": _ask, "db": _db, "alerts": _alerts, "doctor": _doctor
    }  # fmt: skip
    try:
        return commands[args.command](args, load_config(args.config))
    except ValidationError as exc:
        # Pydantic's own message repeats the rejected value, which could be a token.
        for e in exc.errors(include_input=False, include_url=False):
            where = ".".join(str(x) for x in e["loc"])
            print(f"settings error: {where + ': ' if where else ''}{e['msg']}", file=sys.stderr)
    except tomllib.TOMLDecodeError as exc:
        print(f"settings error: the file cannot be read as TOML: {exc}", file=sys.stderr)
    except (
        AlreadyMonitoring,
        PortTaken,
        SchemaError,
        SourceError,
        DeliveryError,
        FileNotFoundError,
        ImportError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
    except KeyboardInterrupt:  # while something was still loading
        print("Stopped.")
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
