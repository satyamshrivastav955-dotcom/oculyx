import pytest
from fastapi.testclient import TestClient

from oculyx.api.server import MonitorBusy, create_app
from oculyx.core.config import ApiConfig
from oculyx.memory.store import EventStore, Verification

NOW = 1_800_000_000.0
TOKEN = "t" * 32
H = {"X-Oculyx": "1"}


class Control:
    def __init__(self):
        self.started, self.jpeg = None, None

    def start(self, source, vlm):
        if self.started:
            raise MonitorBusy("already watching; stop it first")
        self.started = (source, vlm)

    def stop(self):
        self.started = None

    def status(self):
        return {"state": "watching" if self.started else "idle"}

    def live_jpeg(self):
        return self.jpeg


@pytest.fixture
def world(tmp_path):
    store = EventStore(tmp_path / "e.db")
    sid = store.start_session("camera 0", True, NOW - 100)
    store.heartbeat(sid, 90, "stopped")
    store.add_incident(sid, "abc", kind="fall", person=1, ts_start=10, ts_detect=12, rule_score=0.8)
    store.set_verdict("abc", Verification.CONFIRMED, "A man falls.", "m", "yes")
    store.add_observation(sid, 5, "entered", 1, "Person 1 came into view", None)
    (tmp_path / "abc.jpg").write_bytes(b"jpeg")
    store.set_evidence("abc", "abc.jpg", "abc.webm")  # the clip file is missing on purpose
    control = Control()

    def client(**config):
        app = create_app(
            store, control, tmp_path, ApiConfig(**config), static_dir=tmp_path / "none", now=lambda: NOW
        )
        return TestClient(app, base_url="http://127.0.0.1:8780")

    yield client, control
    store.close()


def test_incident_with_timeline_and_evidence(world):
    c = world[0]()
    (row,) = c.get("/api/incidents").json()
    assert row["id"] == "abc" and row["live"] and row["keyframe"] is True
    detail = c.get("/api/incidents/abc").json()
    assert [(o["kind"], o["offset"]) for o in detail["timeline"]] == [("entered", -5)]
    picture = c.get("/api/incidents/abc/keyframe")
    assert picture.content == b"jpeg" and picture.headers["cache-control"] == "no-store"
    assert c.get("/api/incidents/abc/clip").status_code == 404
    assert c.get("/api/incidents/nope").status_code == 404


def test_review_and_ask(world):
    c = world[0]()
    asked = c.post("/api/ask", json={"question": "did anyone fall?"}, headers=H).json()
    assert [r["id"] for r in asked["incidents"]] == ["abc"]
    assert c.put("/api/incidents/abc/review", json={"review": "maybe"}, headers=H).status_code == 422
    assert c.put("/api/incidents/abc/review", json={"review": "false_alarm"}, headers=H).json()["review"]
    assert "dismissed" in c.post("/api/ask", json={"question": "did anyone fall?"}, headers=H).json()["text"]


def test_monitor_control_and_live_picture(world):
    c, control = world[0](), world[1]
    assert c.get("/api/live.jpg").status_code == 204
    assert (
        c.post("/api/monitor", json={"source": " 0 ", "vlm": False}, headers=H).json()["state"] == "watching"
    )
    assert control.started == ("0", False)
    assert c.post("/api/monitor", json={"source": "0"}, headers=H).status_code == 409
    control.jpeg = b"x"
    assert c.get("/api/live.jpg").content == b"x"
    assert c.delete("/api/monitor", headers=H).json()["state"] == "idle"


def test_other_websites_cannot_use_the_local_api(world):
    c = world[0]()
    assert c.get("/api/incidents", headers={"Host": "evil.example"}).status_code == 400  # DNS rebinding
    assert c.post("/api/monitor", json={"source": "0"}).status_code == 403  # no custom header
    assert world[1].started is None


def test_network_access_needs_the_token(world):
    c = world[0](host="0.0.0.0", access_token=TOKEN)  # noqa: S104
    for path in ("status", "incidents", "live.jpg", "incidents/abc/keyframe", "openapi.json"):
        assert c.get(f"/api/{path}").status_code == 401, path
    login = c.post("/api/login", json={"token": TOKEN}, headers=H)
    cookie = login.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and TOKEN not in cookie
    assert c.get("/api/incidents/abc/keyframe").status_code == 200


def test_token_guessing_is_slowed(world):
    c = world[0](host="0.0.0.0", access_token=TOKEN)  # noqa: S104
    codes = [c.post("/api/login", json={"token": "é"}, headers=H).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
