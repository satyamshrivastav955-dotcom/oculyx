"""Problems that keep Oculyx from noticing a fall. They are shown while they last and alerted once.

A monitor that has stopped seeing looks the same as a quiet room, so it has to say so itself.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from oculyx.alerts.policy import Alert, Kind, clock, span
from oculyx.core.types import Severity

QUIET_S = 600.0  # a problem that comes and goes is alerted at most this often
TITLES = {
    Kind.CAMERA_LOST: "Camera not working",
    Kind.POOR_VIEW: "Camera cannot see",
    Kind.TOO_SLOW: "Watching too slowly",
    Kind.LOW_BATTERY: "Battery running out",
    Kind.LOW_DISK: "Disk almost full",
    Kind.MONITOR_FAILED: "Monitoring interrupted",
}


@dataclass(frozen=True)
class Problem:
    kind: Kind
    text: str
    since: float
    told: bool  # an alert was raised for it


class Health:
    def __init__(self, raise_alert: Callable[[Alert], object], now: Callable[[], float] = time.time) -> None:
        self._raise, self._now = raise_alert, now
        self._lock = threading.Lock()
        self._began: dict[Kind, float] = {}
        self._problems: dict[Kind, Problem] = {}
        self._alerted: dict[Kind, float] = {}

    def problems(self) -> list[Problem]:
        with self._lock:
            return list(self._problems.values())

    def clear(self) -> None:
        """Watching was stopped, so nothing is expected to work. Nobody is told: nothing got better."""
        with self._lock:
            self._problems.clear()
            self._began.clear()

    def report(
        self, kind: Kind, text: str | None, *, after_s: float = 0.0, began: float | None = None
    ) -> None:
        """`text` says what is wrong now; None means it is over. It counts once it has lasted `after_s`,
        so that a flickering light, for example, is not a problem. `began` is when it did, if not now."""
        now, alert = self._now(), None
        with self._lock:
            known = self._problems.get(kind)
            if text is None:
                self._began.pop(kind, None)
                if known is not None:
                    del self._problems[kind]
                    # Good news only follows bad news that was actually sent.
                    if kind is Kind.CAMERA_LOST and known.told:
                        gap = f"Nothing was seen for {span(now - known.since)} from {clock(known.since)}."
                        alert = Alert(
                            Kind.CAMERA_BACK,
                            Severity.INFO,
                            "Camera works again",
                            f"The camera works again. {gap}",
                        )
            elif now - (since := self._began.setdefault(kind, began or now)) >= after_s:
                told = known.told if known else now - self._alerted.get(kind, -QUIET_S) >= QUIET_S
                self._problems[kind] = Problem(kind, text, since, told)
                if told and not known:
                    self._alerted[kind] = now
                    alert = Alert(kind, Severity.WARNING, TITLES[kind], text)
        if alert is not None:
            self._raise(alert)
