"""The `oculyx` command."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from oculyx.app.run import BUFFER_S, monitor
from oculyx.core.config import OculyxConfig, load_config
from oculyx.core.doctor import doctor
from oculyx.core.interfaces import Detector, Reasoner
from oculyx.memory.ask import ask, summary
from oculyx.memory.store import EventStore
from oculyx.perceive.source import SourceError, open_source


def _paths(cfg: OculyxConfig) -> tuple[Path, Path]:
    root = cfg.storage.data_dir / "events"
    return root / "oculyx.db", root / "evidence"


def _detector(cfg: OculyxConfig) -> Detector:
    from oculyx.perceive.detectors import RFDetrDetector

    # 0.15 feeds the tracker its low-confidence second stage (BENCHMARKS.md section 5).
    return RFDetrDetector("nano", threshold=0.15, weights_dir=cfg.storage.data_dir / "models" / "rfdetr")


def _reasoner(cfg: OculyxConfig, precision: str) -> Reasoner:
    from oculyx.reason.transformers_reasoner import TransformersReasoner

    return TransformersReasoner(cfg.storage.data_dir / "models" / "qwen3-vl-2b-hf", precision, describe=True)


def _purge(store: EventStore, evidence: Path, cfg: OculyxConfig) -> None:
    if purged := store.purge(time.time() - cfg.storage.retention_days * 86400, evidence):
        print(f"Deleted {purged} session(s) older than {cfg.storage.retention_days} days.")


def _serve(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    import uvicorn

    from oculyx.api.server import STATIC, create_app
    from oculyx.app.service import MonitorService

    if not (STATIC / "index.html").exists():
        print(
            "The dashboard is not built. In apps/dashboard run: npm ci, then npm run build", file=sys.stderr
        )
        return 1
    db, evidence = _paths(cfg)
    store = EventStore(db)
    store.recover()
    _purge(store, evidence, cfg)
    service = MonitorService(store, evidence, lambda: _detector(cfg), lambda: _reasoner(cfg, args.precision))
    try:
        print(f"Oculyx dashboard: http://{cfg.api.host}:{cfg.api.port}  (Ctrl+C stops it)")
        uvicorn.run(
            create_app(store, service, evidence, cfg.api),
            host=cfg.api.host,
            port=cfg.api.port,
            log_level="warning",
            timeout_graceful_shutdown=3,
        )
        return 0
    finally:
        service.close()
        store.close()


def _run(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    from oculyx.perceive.pipeline import PerceivePipeline
    from oculyx.perceive.rules.fall import FallRule
    from oculyx.perceive.tracking import IoUTracker

    db, evidence = _paths(cfg)
    try:
        source = open_source(args.source)
        print("Loading the person detector (this can take a minute)...")
        detector = _detector(cfg)
    except (SourceError, FileNotFoundError, ImportError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    store = EventStore(db)
    try:
        _purge(store, evidence, cfg)
        print(f"Watching {source.name}. Press Ctrl+C to stop.")
        report = monitor(
            source,
            PerceivePipeline(detector, IoUTracker(), [FallRule()], buffer_s=BUFFER_S),
            store,
            evidence,
            None if args.no_vlm else lambda: _reasoner(cfg, args.precision),
            max_seconds=args.seconds,
            annotate=args.annotate,
        )
        print(
            f"\n{report.ended}: {report.watched_s:.1f} s watched, {report.frames} frames, "
            f"{report.incidents} possible fall(s), {report.reconnects} reconnect(s); "
            f"{report.frame_ms_p50} ms per frame (p95 {report.frame_ms_p95})."
        )
        for r in reversed(store.incidents(session_id=report.session_id)):
            print(f"- {summary(store, r)}")
        return 0
    except SourceError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        store.close()
        detector.close()


def _ask(args: argparse.Namespace, cfg: OculyxConfig) -> int:
    db, evidence = _paths(cfg)
    if not db.exists():
        print("Nothing has been monitored yet. Start with: oculyx run --source <video or 0>")
        return 0
    store = EventStore(db)
    try:
        answer = ask(store, " ".join(args.question), time.time())
        print(answer.text)
        for r in answer.incidents:
            for name in (r.keyframe, r.clip):
                if name:
                    print(f"  evidence [{r.id}]: {evidence / name}")
        return 0
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oculyx", description="Private, local fall monitoring.")
    parser.add_argument("--config", type=Path, help="TOML settings file")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="watch a video, webcam or network camera")
    run.add_argument("--source", required=True, help="video file, webcam number (0) or rtsp:// address")
    run.add_argument("--seconds", type=float, help="stop after this many seconds")
    run.add_argument("--no-vlm", action="store_true", help="skip the vision model; falls stay unconfirmed")
    run.add_argument("--precision", choices=["bf16", "nf4"], default="nf4", help="vision model weights")
    run.add_argument("--annotate", type=Path, help="also save a video with boxes (this keeps raw footage)")
    serve = sub.add_parser("serve", help="open the dashboard on this computer")
    serve.add_argument("--precision", choices=["bf16", "nf4"], default="nf4", help="vision model weights")
    q = sub.add_parser("ask", help='ask about saved incidents, e.g. oculyx ask "did anyone fall today?"')
    q.add_argument("question", nargs="+")
    doc = sub.add_parser("doctor", help="detect hardware and report the tier")
    doc.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if args.command == "doctor":
        return doctor(args.json)
    cfg = load_config(args.config)
    return {"run": _run, "serve": _serve, "ask": _ask}[args.command](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
