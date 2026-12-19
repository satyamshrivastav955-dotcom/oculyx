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
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal, Protocol

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from oculyx.core.config import ApiConfig, is_loopback
from oculyx.memory.ask import CONTEXT_S, ask, stamp
from oculyx.memory.store import EventStore, IncidentRow

COOKIE = "oculyx_session"
STATIC = Path(__file__).parent / "static"
MAX_FAILED_LOGINS, LOGIN_WINDOW_S = 5, 60.0
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class MonitorBusy(RuntimeError):
    """A monitor is already running."""


class MonitorControl(Protocol):
    """What the API needs from whatever runs the monitoring loop."""

    def start(self, source: str, vlm: bool) -> None: ...

    def stop(self) -> None: ...

    def status(self) -> dict[str, Any]: ...

    def live_jpeg(self) -> bytes | None: ...


class StartRequest(BaseModel):
    source: str = Field(min_length=1, max_length=2000)
    vlm: bool = True


class LoginRequest(BaseModel):
    token: str = Field(max_length=500)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ReviewRequest(BaseModel):
    review: Literal["", "real", "false_alarm"]


def create_app(
    store: EventStore,
    monitor: MonitorControl,
    evidence_dir: Path,
    config: ApiConfig,
    *,
    static_dir: Path = STATIC,
    now: Callable[[], float] = time.time,
) -> FastAPI:
    app = FastAPI(title="Oculyx", docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    token = config.access_token.get_secret_value() if config.access_token else ""
    # The cookie holds a value derived from the token, so a leaked cookie does not reveal the token.
    session = hmac.new(token.encode(), b"oculyx-session-v1", hashlib.sha256).hexdigest() if token else ""
    failures: deque[float] = deque()

    @app.middleware("http")
    async def guard(request: Request, call_next):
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
            raise HTTPException(404, "no such incident")
        return row

    def as_json(row: IncidentRow) -> dict[str, Any]:
        s = store.session(row.session_id)
        data = asdict(row)
        data |= {"source": s.source, "live": s.live, "when": stamp(s, row.ts_start)}
        data |= {"keyframe": row.keyframe is not None, "clip": row.clip is not None}
        return data

    def evidence(name: str | None, media_type: str) -> FileResponse:
        path = evidence_dir / name if name else None
        if path is None or not path.is_file():
            raise HTTPException(404, "no evidence saved")
        return FileResponse(path, media_type=media_type)

    @app.post("/api/login")
    def login(body: LoginRequest, request: Request, response: Response) -> dict[str, bool]:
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
        return {"ok": True}

    @app.get("/api/status")
    def status() -> dict[str, Any]:
        return monitor.status()

    @app.post("/api/monitor")
    def start(body: StartRequest) -> dict[str, Any]:
        try:
            monitor.start(body.source.strip(), body.vlm)
        except MonitorBusy as exc:
            raise HTTPException(409, str(exc)) from exc
        return monitor.status()

    @app.delete("/api/monitor")
    def stop() -> dict[str, Any]:
        monitor.stop()
        return monitor.status()

    @app.get("/api/live.jpg")
    def live() -> Response:
        jpeg = monitor.live_jpeg()
        return Response(jpeg, media_type="image/jpeg") if jpeg else Response(status_code=204)

    @app.get("/api/incidents")
    def incidents(limit: int = 100) -> list[dict[str, Any]]:
        return [as_json(r) for r in store.incidents(limit=max(1, min(limit, 500)))]

    @app.get("/api/incidents/{incident_id}")
    def incident(incident_id: str) -> dict[str, Any]:
        row = found(incident_id)
        s = store.session(row.session_id)
        end = max(row.ts_start + CONTEXT_S, row.outcome_ts or 0.0)
        timeline = [
            {
                "ts": o.ts,
                "offset": o.ts - row.ts_start,
                "when": stamp(s, o.ts),
                "kind": o.kind,
                "text": o.text,
            }
            for o in store.observations(row.session_id, row.ts_start - CONTEXT_S, end)
        ]
        return as_json(row) | {"timeline": timeline}

    @app.put("/api/incidents/{incident_id}/review")
    def review(incident_id: str, body: ReviewRequest) -> dict[str, Any]:
        found(incident_id)
        store.set_review(incident_id, body.review)
        return incident(incident_id)

    @app.get("/api/incidents/{incident_id}/keyframe")
    def keyframe(incident_id: str) -> FileResponse:
        return evidence(found(incident_id).keyframe, "image/jpeg")

    @app.get("/api/incidents/{incident_id}/clip")
    def clip(incident_id: str) -> FileResponse:
        return evidence(found(incident_id).clip, "video/webm")

    @app.post("/api/ask")
    def question(body: AskRequest) -> dict[str, Any]:
        answer = ask(store, body.question, now())
        return {"text": answer.text, "incidents": [as_json(r) for r in answer.incidents]}

    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True))
    return app
