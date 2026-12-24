"""Raises alerts from stored incidents, and delivers them.

Each alert is written to the store before anything is sent (an outbox), so a crash can delay a push but
not lose it. Delivery is therefore at least once. Two threads: deciding never waits for the network.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

from oculyx.alerts.policy import MAX_AGE_S, Alert, Kind, next_alert
from oculyx.alerts.push import DeliveryError, Sender
from oculyx.core.config import AlertsConfig
from oculyx.core.types import Severity
from oculyx.memory.store import AlertRow, Delivery, EventStore

log = logging.getLogger(__name__)
TICK_S = 0.25  # the longest that a finished verdict waits to become an alert
MAX_ATTEMPTS = 8  # with doubling pauses, about four minutes of trying


class AlertManager:
    def __init__(
        self,
        store: EventStore,
        cfg: AlertsConfig,
        evidence_dir: Path,
        sender: Sender | None = None,
        *,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._store, self._cfg, self._evidence, self._sender = store, cfg, evidence_dir, sender
        self._now = now
        self._next_try: dict[int, float] = {}
        self._closing = threading.Event()
        self._queued = threading.Event()
        self._threads = [
            threading.Thread(target=self._decide_loop, name="oculyx-alerts", daemon=True),
            threading.Thread(target=self._deliver_loop, name="oculyx-push", daemon=True),
        ]

    def start(self) -> None:
        for t in self._threads:
            t.start()

    def close(self) -> None:
        """One last look for anything due, then stop. Unsent alerts stay queued for the next start."""
        self._closing.set()
        self._queued.set()
        for t in self._threads:
            if t.is_alive():
                t.join()

    def raise_alert(self, alert: Alert, incident_id: str | None = None) -> int:
        delivery = Delivery.QUEUED if self._sender else Delivery.LOCAL
        alert_id = self._store.add_alert(
            alert.kind, alert.severity, alert.title, alert.body, self._now(), delivery, incident_id
        )
        log.info("alert %s: %s", alert_id, alert.kind)
        self._queued.set()
        return alert_id

    def test(self) -> int:
        """Lets someone check that their phone really receives alerts."""
        return self.raise_alert(
            Alert(Kind.TEST, Severity.INFO, "Test alert", "Oculyx alerts reach this device.")
        )

    # ---- deciding

    def decide(self) -> None:
        """Raise whatever is due now."""
        now = self._now()
        live: dict[int, bool] = {}
        for incident in self._store.incidents(wall=(now - MAX_AGE_S, now)):
            sid = incident.session_id
            if sid not in live:
                live[sid] = self._store.session(sid).live
            if not live[sid]:
                continue  # a recorded video is analysed on purpose, by someone who is looking at it
            sent = self._store.alerts(incident_id=incident.id)
            if alert := next_alert(incident, sent, now, self._cfg):
                self.raise_alert(alert, incident.id)

    def _decide_loop(self) -> None:
        while True:
            closing = self._closing.wait(TICK_S)
            try:
                self.decide()
            except Exception:  # alerting must outlive any single failure
                log.exception("could not check for alerts")
            if closing:
                return

    # ---- delivering

    def deliver(self) -> float | None:
        """Send what is queued and due. Returns when to look again, or None if nothing is waiting."""
        if self._sender is None:
            return None
        now, waiting = self._now(), []
        for alert in reversed(self._store.alerts(delivery=Delivery.QUEUED)):  # oldest first
            due = self._next_try.get(alert.id, 0.0)
            if now >= due:
                again = self._attempt(alert, now)
                if again is None:
                    self._next_try.pop(alert.id, None)
                    continue
                due = self._next_try[alert.id] = again
            waiting.append(due)
        return min(waiting, default=None)

    def _attempt(self, alert: AlertRow, now: float) -> float | None:
        """None when finished with this alert, otherwise when to try again."""
        assert self._sender is not None
        if now - alert.created > MAX_AGE_S:
            self._store.set_delivery(alert.id, Delivery.FAILED, alert.attempts, "too old to send")
            return None
        attempts = alert.attempts + 1
        try:
            self._sender.send(alert, self._picture(alert) if self._sender.wants_picture else None)
        except DeliveryError as exc:
            if exc.retry and attempts < MAX_ATTEMPTS:
                self._store.set_delivery(alert.id, Delivery.QUEUED, attempts, str(exc))
                return now + 2.0**attempts
            log.warning("alert %s was not delivered: %s", alert.id, exc)
            self._store.set_delivery(alert.id, Delivery.FAILED, attempts, str(exc))
            return None
        self._store.set_delivery(alert.id, Delivery.SENT, attempts)
        return None

    def _picture(self, alert: AlertRow) -> bytes | None:
        incident = self._store.incident(alert.incident_id) if alert.incident_id else None
        if incident is None or not incident.keyframe:
            return None
        try:
            return (self._evidence / incident.keyframe).read_bytes()
        except OSError:
            return None

    def _deliver_loop(self) -> None:
        while not self._closing.is_set():
            self._queued.clear()
            again = None
            try:
                again = self.deliver()
            except Exception:
                log.exception("could not deliver alerts")
                again = self._now() + 5
            self._queued.wait(None if again is None else max(0.1, again - self._now()))
