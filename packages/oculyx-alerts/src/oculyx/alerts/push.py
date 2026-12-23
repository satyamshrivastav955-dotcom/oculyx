"""Delivers alerts to a phone or another system: ntfy (https://ntfy.sh, also self-hosted) or a webhook.

This is the only code in Oculyx that sends anything off the computer, and it is off by default. A push
holds the time and state of an incident. The model's description never leaves, and a picture does only if
`alerts.send_picture` is set. Redirects are refused, because following one would hand the access token to
another server.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from email.header import Header
from http.client import HTTPException
from typing import Protocol

from oculyx.core.config import AlertsConfig
from oculyx.core.types import Severity
from oculyx.memory.store import AlertRow

NTFY_PRIORITY = {Severity.INFO: 2, Severity.NOTICE: 3, Severity.WARNING: 4, Severity.CRITICAL: 5}


class DeliveryError(RuntimeError):
    """`retry` says whether trying again later can help."""

    def __init__(self, message: str, retry: bool) -> None:
        super().__init__(message)
        self.retry = retry


class Sender(Protocol):
    wants_picture: bool

    def send(self, alert: AlertRow, picture: bytes | None) -> None:
        """Raises DeliveryError if the alert did not arrive."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


class HttpSender:
    def __init__(self, cfg: AlertsConfig, timeout_s: float = 10.0) -> None:
        if cfg.push == "off" or cfg.url is None:
            raise ValueError("no push address is configured")
        self._cfg, self._url, self._timeout = cfg, str(cfg.url), timeout_s
        self._open = urllib.request.build_opener(_NoRedirects).open
        self.wants_picture = cfg.send_picture

    def send(self, alert: AlertRow, picture: bytes | None) -> None:
        build = self._ntfy if self._cfg.push == "ntfy" else self._webhook
        body, headers = build(alert, picture if self.wants_picture else None)
        if self._cfg.token:
            headers["Authorization"] = f"Bearer {self._cfg.token.get_secret_value()}"
        request = urllib.request.Request(self._url, data=body, headers=headers, method="POST")  # noqa: S310
        try:
            with self._open(request, timeout=self._timeout):
                pass
        except urllib.error.HTTPError as exc:
            exc.close()
            retry = exc.code == 429 or exc.code >= 500
            raise DeliveryError(f"the server answered {exc.code}", retry) from None
        except (OSError, HTTPException) as exc:
            # No network, a timeout, a TLS failure, not a web server. The message could show the address.
            raise DeliveryError(f"could not reach the server ({type(exc).__name__})", True) from None

    def _link(self, alert: AlertRow) -> str | None:
        if self._cfg.dashboard_url is None:
            return None
        base = str(self._cfg.dashboard_url).rstrip("/")
        return f"{base}/#incident={alert.incident_id}" if alert.incident_id else base

    def _ntfy(self, alert: AlertRow, picture: bytes | None) -> tuple[bytes, dict[str, str]]:
        headers = {
            "Title": _header(alert.title),
            "Priority": str(NTFY_PRIORITY[Severity(alert.severity)]),
        }
        if link := self._link(alert):
            headers["Click"] = link
        if picture is None:
            return alert.body.encode(), headers
        return picture, headers | {"Message": _header(alert.body), "Filename": "incident.jpg"}

    def _webhook(self, alert: AlertRow, picture: bytes | None) -> tuple[bytes, dict[str, str]]:
        payload = {
            "id": alert.id,  # delivery is at least once, so a receiver can use this to drop repeats
            "kind": alert.kind,
            "severity": Severity(alert.severity).name.lower(),
            "title": alert.title,
            "body": alert.body,
            "created": alert.created,
            "incident_id": alert.incident_id,
            "url": self._link(alert),
        }
        if picture is not None:
            payload["picture_jpeg_base64"] = base64.b64encode(picture).decode()
        return json.dumps(payload).encode(), {"Content-Type": "application/json"}


def _header(text: str) -> str:
    return text if text.isascii() else Header(text, "utf-8", maxlinelen=10_000).encode()
