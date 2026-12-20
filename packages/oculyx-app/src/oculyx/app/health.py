"""Problems that keep Oculyx from noticing a fall. They are shown while they last and alerted once.

A monitor that has stopped seeing looks the same as a quiet room, so it has to say so itself.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from oculyx.alerts.policy import Alert, Kind, clock
from oculyx.core.types import Severity

QUIET_S = 600.0  # a problem that comes and goes is alerted at most this often
TITLES = {
    Kind.CAMERA_LOST: "Camera not working",
    Kind.POOR_VIEW: "Camera cannot see",
    Kind.LOW_BATTERY: "Battery running out",
    Kind.LOW_DISK: "Disk almost full",
    Kind.MONITOR_FAILED: "Monitoring interrupted",
}


@dataclass(frozen=True)
class Problem:
    kind: Kind
    text: str
    since: float


class Health:
    def __init__(self, raise_alert: Callable[[Alert], object], now: Callable[[], float] = time.time) -> None:
        self._raise, self._now = raise_alert, now
        self._lock = threading.Lock()
        self._problems: dict[Kind, Problem] = {}
        self._alerted: dict[Kind, float] = {}

    def problems(self) -> list[Problem]:
        with self._lock:
            return list(self._problems.values())

    def report(self, kind: Kind, text: str | None) -> None:
        """`text` says what is wrong now; None means this problem is over."""
        now, alert = self._now(), None
        with self._lock:
            known = self._problems.get(kind)
            if text is None:
                if known is not None:
                    del self._problems[kind]
                    # Good news only follows bad news that was actually sent.
                    if kind is Kind.CAMERA_LOST and self._alerted.get(kind, 0.0) >= known.since:
                        away = f"The camera works again. Nothing was seen from {clock(known.since)}"
                        alert = Alert(
                            Kind.CAMERA_BACK, Severity.INFO, "Camera works again", f"{away} to {clock(now)}."
                        )
            elif known is None:
                self._problems[kind] = Problem(kind, text, now)
                if now - self._alerted.get(kind, -QUIET_S) >= QUIET_S:
                    self._alerted[kind] = now
                    alert = Alert(kind, Severity.WARNING, TITLES[kind], text)
            elif known.text != text:
                self._problems[kind] = Problem(kind, text, known.since)
        if alert is not None:
            self._raise(alert)
