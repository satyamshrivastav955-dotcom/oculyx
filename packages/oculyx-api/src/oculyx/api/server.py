"""HTTP API and dashboard host.

Access rules:
- On loopback no login is needed, but only requests addressed to a loopback name are served, so a
  website cannot reach the API by pointing its own domain at 127.0.0.1 (DNS rebinding).
- On any other address every /api route needs the access token, exchanged once for a cookie so that
  <img> and <video> work without putting the token in a URL.
- State-changing requests need an `X-Oculyx` header. Browsers do not let other sites send it.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Protocol

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from oculyx.api.models import (
    Activity,
    Alert,
    Answer,
    AskRequest,
    Incident,
    IncidentDetail,
    IncidentMark,
    LoginRequest,
    Ok,
    ReviewRequest,
    StartRequest,
    Status,
    TimelineEntry,
    Watched,
)
from oculyx.core.config import ApiConfig, is_loopback
from oculyx.core.types import Severity
from oculyx.memory.ask import CONTEXT_S, ask
from oculyx.memory.store import AlertRow, EventStore, IncidentRow, Verification
from oculyx.memory.when import stamp

COOKIE = "oculyx_session"
STATIC = Path(__file__).parent / "static"
MAX_FAILED_LOGINS, LOGIN_WINDOW_S = 5, 60.0
DAY_S = 86400.0
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class MonitorBusy(RuntimeError):
    """A monitor is already running."""


class BadSource(ValueError):
    """The video or camera address cannot be used."""


class MonitorControl(Protocol):
    """What the API needs from whatever runs the monitoring loop."""

    def start(self, source: str, vlm: bool) -> None: ...

    def stop(self) -> None: ...

    def status(self) -> dict[str, Any]: ...

    def live_jpeg(self) -> bytes | None: ...

    def matches(self, question: str, texts: Sequence[str]) -> list[float] | None: ...


def create_app(
    store: EventStore,
    monitor: MonitorControl,
    evidence_dir: Path,
    config: ApiConfig,
    *,
    send_test_alert: Callable[[], object] = lambda: None,
    static_dir: Path = STATIC,
    now: Callable[[], float] = time.time,
) -> FastAPI:
    app = FastAPI(title="Oculyx", version="1", docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    token = config.access_token.get_secret_value() if config.access_token else ""
    # The cookie holds a value derived from the token, so a leaked cookie does not reveal the token.
    session = hmac.new(token.encode(), b"oculyx-session-v1", hashlib.sha256).hexdigest() if token else ""
    failures: deque[float] = deque()

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        if path.startswith("/api/"):
            if request.method not in ("GET", "HEAD") and "x-oculyx" not in request.headers:
                return JSONResponse({"detail": "missing X-Oculyx header"}, 403)
            if session and path != "/api/login":
                given = request.cookies.get(COOKIE, "")
                if not hmac.compare_digest(given.encode(), session.encode()):
                    return JSONResponse({"detail": "login required"}, 401)
        response = await call_next(request)
        response.headers.update(HEADERS)
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"  # pictures of a home stay out of caches
        return response

    if is_loopback(config.host):
        # Added last, so it runs first.
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])

    def found(incident_id: str) -> IncidentRow:
        row = store.incident(incident_id)
        if row is None:
            raise HTTPException(404, "There is no such incident. It may have been deleted.")
        return row

    def as_incident(row: IncidentRow) -> Incident:
        s = store.session(row.session_id)
        saved = {"keyframe": row.keyframe is not None, "clip": row.clip is not None}
        where = {"source": s.source, "live": s.live, "when": stamp(s, row.ts_start)}
        return Incident.model_validate({**asdict(row), **saved, **where, "dismissed": row.dismissed})

    def as_alert(row: AlertRow) -> Alert:
        return Alert.model_validate({**asdict(row), "severity": Severity(row.severity).name.lower()})

    def evidence(name: str | None, media_type: str) -> FileResponse:
        path = evidence_dir / name if name else None
        if path is None or not path.is_file():
            raise HTTPException(404, "no evidence saved")
        return FileResponse(path, media_type=media_type)

    # ---- access

    @app.get("/healthz")
    def alive() -> Ok:
        """Whether the server answers. Needs no login and says nothing else."""
        return Ok()

    @app.post("/api/login")
    def login(body: LoginRequest, request: Request, response: Response) -> Ok:
        """Exchange the access token for a cookie. Five wrong tries a minute are allowed."""
        t = time.monotonic()
        while failures and t - failures[0] > LOGIN_WINDOW_S:
            failures.popleft()
        if len(failures) >= MAX_FAILED_LOGINS:
            raise HTTPException(429, "too many attempts; wait a minute")
        if token and not hmac.compare_digest(body.token.encode(), token.encode()):
            failures.append(t)
            raise HTTPException(401, "wrong token")
        if token:
            secure = request.url.scheme == "https"
            response.set_cookie(COOKIE, session, httponly=True, samesite="strict", secure=secure)
        return Ok()

    # ---- monitoring

    @app.get("/api/status")
    def status() -> Status:
        """What is being watched, how fast, and any problem that keeps falls from being noticed."""
        return Status(**monitor.status())

    @app.post("/api/monitor")
    def start(body: StartRequest) -> Status:
        """Start watching a webcam number, an rtsp:// address or a video file."""
        try:
            monitor.start(body.source.strip(), body.vlm)
        except MonitorBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        except BadSource as exc:
            raise HTTPException(400, str(exc)) from exc
        return status()

    @app.delete("/api/monitor")
    def stop() -> Status:
        """Stop watching. Incidents that are still being checked are finished first."""
        monitor.stop()
        return status()

    @app.get("/api/live.jpg", response_class=Response)
    def live() -> Response:
        """The latest picture with a box around each person; 204 if nothing is being watched."""
        jpeg = monitor.live_jpeg()
        return Response(jpeg, media_type="image/jpeg") if jpeg else Response(status_code=204)

    @app.get("/api/activity")
    def activity(
        start: Annotated[float | None, Query(description="Unix time; a day ago if left out")] = None,
        end: Annotated[float | None, Query(description="Unix time; now if left out")] = None,
    ) -> Activity:
        """When live cameras were watched, and the incidents in that time. Gaps were not watched."""
        end = now() if end is None else end
        start = end - DAY_S if start is None else start
        live_sessions = {s.id: s for s in store.sessions() if s.live}
        spans = [
            Watched(start=max(s.started, start), end=min(s.started + s.watched_s, end), source=s.source)
            for s in live_sessions.values()
            if s.watched_s and s.started < end and s.started + s.watched_s > start
        ]
        marks = [
            IncidentMark(id=r.id, wall=r.wall, dismissed=r.dismissed)
            for r in store.incidents(wall=(start, end), limit=1000)
            if r.session_id in live_sessions
        ]
        return Activity(start=start, end=end, watched=sorted(spans, key=lambda x: x.start), incidents=marks)

    # ---- incidents

    @app.get("/api/incidents")
    def incidents(limit: Annotated[int, Query(ge=1, le=500)] = 100) -> list[Incident]:
        """Possible falls, newest first, including dismissed ones."""
        return [as_incident(r) for r in store.incidents(limit=limit)]

    @app.get("/api/incidents/{incident_id}")
    def incident(incident_id: str) -> IncidentDetail:
        """One incident with what was recorded in the minute before and after it."""
        row = found(incident_id)
        s = store.session(row.session_id)
        end = max(row.ts_start + CONTEXT_S, row.outcome_ts or 0.0)
        timeline = [
            TimelineEntry(ts=o.ts, offset=o.ts - row.ts_start, when=stamp(s, o.ts), kind=o.kind, text=o.text)
            for o in store.observations(row.session_id, row.ts_start - CONTEXT_S, end)
        ]
        return IncidentDetail(**as_incident(row).model_dump(), timeline=timeline)

    @app.put("/api/incidents/{incident_id}/review")
    def review(incident_id: str, body: ReviewRequest) -> IncidentDetail:
        """Say whether it was a real fall. This outranks the vision model."""
        found(incident_id)
        store.set_review(incident_id, body.review)
        return incident(incident_id)

    @app.delete("/api/incidents/{incident_id}")
    def delete(incident_id: str) -> Ok:
        """Delete an incident for good, with its picture, clip and alerts."""
        if found(incident_id).verification == Verification.PENDING:
            raise HTTPException(409, "this incident is still being checked; try again in a moment")
        store.delete_incident(incident_id, evidence_dir)
        return Ok()

    @app.get("/api/incidents/{incident_id}/keyframe", response_class=FileResponse)
    def keyframe(incident_id: str) -> FileResponse:
        """The picture taken when the fall was noticed."""
        return evidence(found(incident_id).keyframe, "image/jpeg")

    @app.get("/api/incidents/{incident_id}/clip", response_class=FileResponse)
    def clip(incident_id: str) -> FileResponse:
        """The few seconds around the fall."""
        return evidence(found(incident_id).clip, "video/webm")

    @app.post("/api/ask")
    def question(body: AskRequest) -> Answer:
        """Answer a question from saved incidents: "Did anyone fall near the bed last night?"

        The answer lists what was recorded and is not written by a language model. The vision model, while
        it is loaded, only decides which descriptions fit the question."""
        answer = ask(store, body.question, now(), monitor.matches)
        return Answer(text=answer.text, incidents=[as_incident(r) for r in answer.incidents])

    # ---- alerts

    @app.get("/api/alerts")
    def alerts(limit: Annotated[int, Query(ge=1, le=500)] = 50) -> list[Alert]:
        """Alerts, newest first, and whether each reached the phone."""
        return [as_alert(a) for a in store.alerts(limit=limit)]

    @app.post("/api/alerts/{alert_id}/acknowledge")
    def acknowledge(alert_id: int) -> Ok:
        """Someone is responding. This also stops reminders for the same incident."""
        if not store.acknowledge(alert_id, now()):
            raise HTTPException(404, "no such alert")
        return Ok()

    @app.post("/api/alerts/test")
    def test_alert() -> Ok:
        """Raise a test alert, to check that a phone really receives them."""
        send_test_alert()
        return Ok()

    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
