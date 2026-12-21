"""Requests and responses of the HTTP API. docs/API.md is generated from these."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Ok(BaseModel):
    ok: bool = True


class LoginRequest(BaseModel):
    token: str = Field(max_length=500)


class StartRequest(BaseModel):
    source: str = Field(min_length=1, max_length=2000)
    vlm: bool = Field(True, description="check each possible fall with the vision model")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class ReviewRequest(BaseModel):
    review: Literal["", "real", "false_alarm"]


class Problem(BaseModel):
    kind: str
    text: str
    since: float


class Status(BaseModel):
    state: Literal["idle", "loading", "connecting", "watching", "reconnecting", "stopping"]
    source: str = ""
    vlm: bool = False
    error: str = ""
    problems: list[Problem] = []
    vision: str = Field("off", description="vision model: off, not loaded, loading, ready or failed")
    push: str = Field("off", description="where alerts go besides the dashboard")
    confirm_from: float = Field(1.0, description="model score from which a fall counts as confirmed")
    reject_below: float = Field(0.0, description="model score below which it counts as not a fall")
    watched_s: float | None = None
    frames: int | None = None
    fps: float | None = Field(None, description="pictures analysed per second just now")
    frame_ms_p50: float | None = None
    frame_ms_p95: float | None = None
    ram_used_mb: int | None = None
    ram_total_mb: int | None = None
    gpu_used_mb: int | None = None
    gpu_total_mb: int | None = None


class Incident(BaseModel):
    id: str
    person: int
    ts_start: float = Field(description="seconds into the recording")
    ts_detect: float
    wall: float = Field(description="Unix time; for a video file, when it was analysed")
    when: str
    source: str
    live: bool
    verification: Literal["pending", "confirmed", "rejected", "unconfirmed"]
    probability: float | None = Field(description="the vision model's own estimate that this was a fall")
    outcome: Literal["down", "recovered", "lost"]
    outcome_ts: float | None
    last_seen_ts: float
    rule_score: float
    description: str = Field(description="written by the vision model; can be wrong")
    model: str
    note: str
    review: Literal["", "real", "false_alarm"]
    dismissed: bool
    keyframe: bool
    clip: bool


class TimelineEntry(BaseModel):
    ts: float
    offset: float = Field(description="seconds from the start of the fall")
    when: str
    kind: str
    text: str


class IncidentDetail(Incident):
    timeline: list[TimelineEntry]


class Answer(BaseModel):
    text: str
    incidents: list[Incident]


class Alert(BaseModel):
    id: int
    incident_id: str | None
    kind: str
    severity: Literal["info", "notice", "warning", "critical"]
    title: str
    body: str
    created: float
    delivery: Literal["local", "queued", "sent", "failed"]
    attempts: int
    error: str
    acknowledged: float | None


class Watched(BaseModel):
    start: float
    end: float
    source: str


class IncidentMark(BaseModel):
    id: str
    wall: float
    dismissed: bool


class Activity(BaseModel):
    start: float
    end: float
    watched: list[Watched]
    incidents: list[IncidentMark]
