"""How long does it take from a fall until the phone is told, in the real program?

The benchmark works with saved detections, so it knows when the rule noticed a fall and how long the vision
model took, but not what comes in between: waiting for the last pictures, deciding on the alarm, sending it.
Here every fifth development clip with a fall is played at its real speed, as if it came from a camera,
through the product's own monitor, database and alerts. A small web server on this computer stands in for
the phone. Falls whose video ends before the clip around them would be complete are left out.

    python experiments/delay.py    # about two minutes on the GPU
"""

from __future__ import annotations

import json
import statistics
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from oculyx.alerts.manager import AlertManager
from oculyx.alerts.push import HttpSender
from oculyx.app.service import MonitorService
from oculyx.bench.cli import filter_clips, rule_system
from oculyx.bench.runner import environment
from oculyx.bench.schema import load_suite
from oculyx.core.config import AlertsConfig, OculyxConfig
from oculyx.core.shared import Shared
from oculyx.memory.store import EventStore
from oculyx.perceive.detectors import RFDetrDetector
from oculyx.reason.transformers_reasoner import TransformersReasoner

RECORD = Path("bench/records/alarm-delay-dev.json")
STEPS = ("noticed_s", "raised_s", "received_s")  # after the labelled beginning of the fall


class Phone(BaseHTTPRequestHandler):
    received: list[tuple[float, dict]] = []

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.received.append((time.time(), body))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_) -> None:
        pass


def wait_until(done, seconds: float) -> None:
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise TimeoutError("the monitor did not finish")
        time.sleep(0.05)


def main() -> None:
    env, clips = environment(), filter_clips(load_suite(Path("data/suites/gmdcsa24")), [], ["subject=4"])
    system = rule_system()
    chosen = []
    for clip in clips:
        if clip.events and (found := system.candidates(clip)) and found[0].clip_span[1] < clip.duration_s:
            chosen.append(clip)
    chosen = chosen[::5]

    phone = HTTPServer(("127.0.0.1", 0), Phone)
    threading.Thread(target=phone.serve_forever, daemon=True).start()
    cfg = OculyxConfig(
        alerts=AlertsConfig(push="webhook", url=f"http://127.0.0.1:{phone.server_port}/")  # type: ignore[arg-type]
    )
    rows, without_alarm = [], []
    with tempfile.TemporaryDirectory() as folder:
        store = EventStore(Path(folder) / "oculyx.db")
        evidence = Path(folder) / "evidence"
        alerts = AlertManager(store, cfg.alerts, evidence, HttpSender(cfg.alerts))
        alerts.start()
        detector = Shared(lambda: RFDetrDetector(cfg.detector.size, cfg.detector.threshold))
        service = MonitorService(store, evidence, detector, Shared(TransformersReasoner), cfg)
        # The first check of a run also prepares the graphics card, so the first clip is played twice.
        for n, clip in enumerate([chosen[0], *chosen]):
            Phone.received.clear()
            service.start(f"replay:{clip.path}", True)
            wait_until(lambda: service.status()["state"] == "idle", 120)
            latest = max(s.id for s in store.sessions())
            incidents = [i for i in store.incidents(limit=-1) if i.session_id == latest]
            if n == 0:
                continue
            if not incidents or incidents[-1].dismissed:
                without_alarm.append(clip.clip_id)
                continue
            first = incidents[-1]  # the newest comes first
            # The phone also hears what became of an earlier fall, so only messages about this one count.
            wait_until(lambda first=first: any(b["incident_id"] == first.id for _, b in Phone.received), 10)
            received = min(t for t, b in Phone.received if b["incident_id"] == first.id)
            began = store.session(first.session_id).started + clip.events[0].start_s
            raised = store.alerts(incident_id=first.id)[-1].created
            row = {
                "clip": clip.clip_id,
                "noticed_s": round(first.wall_at(first.ts_detect) - began, 2),
                "raised_s": round(raised - began, 2),
                "received_s": round(received - began, 2),
                "verdict": str(first.verification),
            }
            rows.append(row)
            print(row, flush=True)
        service.close()
        alerts.close()
        store.close()
    phone.shutdown()
    summary = {
        s: {"median": statistics.median(r[s] for r in rows), "slowest": max(r[s] for r in rows)}
        for s in STEPS
    }
    summary["from_noticed_to_received_s"] = round(
        statistics.median(r["received_s"] - r["noticed_s"] for r in rows), 2
    )
    print(summary)
    record = {
        "schema": "oculyx.alarm-delay/1",
        "suite": "gmdcsa24[!subject=4]",
        "env": env,
        "rows": rows,
        "without_alarm": without_alarm,
        "summary": summary,
    }
    RECORD.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"record: {RECORD}")


if __name__ == "__main__":
    main()
