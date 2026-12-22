import pytest
from fastapi.testclient import TestClient

from oculyx.api.server import BadSource, MonitorBusy, create_app
from oculyx.core.config import ApiConfig
from oculyx.memory.store import Delivery, EventStore, Verification

NOW = 1_800_000_000.0
TOKEN = "t" * 32
H = {"X-Oculyx": "1"}


class Control:
    def __init__(self):
        self.started, self.jpeg = None, None

    def start(self, source, vlm):
        if self.started:
            raise MonitorBusy("already watching; stop it first")
        if source == "missing.mp4":
            raise BadSource("no such video: missing.mp4")
        self.started = (source, vlm)

    def stop(self):
        self.started = None

    def status(self):
        problem = {"kind": "poor_view", "text": "The picture is too dark to see people.", "since": NOW}
        return {"state": "watching" if self.started else "idle", "problems": [problem]}

    def live_jpeg(self):
        return self.jpeg

    def matches(self, question, texts):
        return [0.9 if question == "stairs" else 0.1 for _ in texts]


class World:
    def __init__(self, tmp_path):
        self.store, self.control, self.dir, self.tests = (
            EventStore(tmp_path / "e.db"),
            Control(),
            tmp_path,
            [],
        )

    def client(self, **config):
        app = create_app(
            self.store,
            self.control,
            self.dir,
            ApiConfig(**config),
            send_test_alert=lambda: self.tests.append(1),
            static_dir=self.dir / "none",
            now=lambda: NOW,
        )
        return TestClient(app, base_url="http://127.0.0.1:8780")


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    sid = w.store.start_session("camera 0", True, NOW - 100)
    w.store.heartbeat(sid, 90, "stopped")
    w.store.add_incident(sid, "abc", kind="fall", person=1, ts_start=10, ts_detect=12, rule_score=0.8)
    w.store.set_verdict("abc", Verification.CONFIRMED, model="m", probability=0.93)
    w.store.set_description("abc", "A man falls.")
    w.store.add_observation(sid, 5, "entered", 1, "Person 1 came into view", None)
    (tmp_path / "abc.jpg").write_bytes(b"jpeg")
    w.store.set_evidence("abc", "abc.jpg", "abc.webm")  # the clip file is missing on purpose
    yield w
    w.store.close()


def test_incident_with_timeline_and_evidence(world):
    c = world.client()
    (row,) = c.get("/api/incidents").json()
    assert row["id"] == "abc" and row["live"] and row["keyframe"] is True and row["probability"] == 0.93
    detail = c.get("/api/incidents/abc").json()
    assert [(o["kind"], o["offset"]) for o in detail["timeline"]] == [("entered", -5)]
    picture = c.get("/api/incidents/abc/keyframe")
    assert picture.content == b"jpeg" and picture.headers["cache-control"] == "no-store"
    assert c.get("/api/incidents/abc/clip").status_code == 404
    assert c.get("/api/incidents/nope").status_code == 404
    assert c.get("/api/incidents?limit=0").status_code == 422


def test_review_and_ask(world):
    c = world.client()
    asked = c.post("/api/ask", json={"question": "did anyone fall?"}, headers=H).json()
    assert [r["id"] for r in asked["incidents"]] == ["abc"]
    for place, answer in (("stairs", '1 possible fall that fits "stairs"'), ("door", "No description fits")):
        asked = c.post("/api/ask", json={"question": f"did anyone fall near the {place}?"}, headers=H).json()
        assert answer in asked["text"]
    assert c.put("/api/incidents/abc/review", json={"review": "maybe"}, headers=H).status_code == 422
    assert c.put("/api/incidents/abc/review", json={"review": "false_alarm"}, headers=H).json()["dismissed"]
    assert "dismissed" in c.post("/api/ask", json={"question": "did anyone fall?"}, headers=H).json()["text"]


def test_delete_an_incident(world):
    c = world.client()
    world.store.set_verdict("abc", Verification.PENDING)
    assert c.delete("/api/incidents/abc", headers=H).status_code == 409  # its clip is still being saved
    world.store.set_verdict("abc", Verification.CONFIRMED)
    assert c.delete("/api/incidents/abc").status_code == 403
    assert c.delete("/api/incidents/abc", headers=H).status_code == 200
    assert c.get("/api/incidents").json() == [] and not (world.dir / "abc.jpg").exists()
    assert c.delete("/api/incidents/abc", headers=H).status_code == 404


def test_alerts_are_listed_and_acknowledged(world):
    c = world.client()
    fall = world.store.add_alert("fall", 3, "Likely fall", "Someone fell.", NOW, Delivery.SENT, "abc")
    (a,) = c.get("/api/alerts").json()
    assert (a["severity"], a["delivery"], a["acknowledged"]) == ("critical", "sent", None)
    assert c.post(f"/api/alerts/{fall}/acknowledge", headers=H).json() == {"ok": True}
    assert c.get("/api/alerts").json()[0]["acknowledged"] == NOW
    assert c.post("/api/alerts/99/acknowledge", headers=H).status_code == 404
    assert c.post("/api/alerts/test", headers=H).status_code == 200 and world.tests == [1]


def test_activity_shows_what_was_watched_and_leaves_recordings_out(world):
    s = world.store
    s.heartbeat(s.start_session("old camera", True, NOW - 90_000), 10, "stopped")
    s.heartbeat(s.start_session("clip.mp4", False, NOW - 50), 40, "complete")
    a = world.client().get("/api/activity").json()
    assert a["end"] - a["start"] == 86400
    assert [(w["start"] - NOW, w["end"] - NOW) for w in a["watched"]] == [(-100, -10)]
    assert a["incidents"] == [{"id": "abc", "wall": NOW - 90, "dismissed": False}]
    cut = world.client().get("/api/activity", params={"start": NOW - 60, "end": NOW - 20}).json()
    assert [(w["start"] - NOW, w["end"] - NOW) for w in cut["watched"]] == [(-60, -20)]


def test_monitor_control_and_live_picture(world):
    c, control = world.client(), world.control
    assert c.get("/api/live.jpg").status_code == 204
    missing = c.post("/api/monitor", json={"source": "missing.mp4"}, headers=H)
    assert missing.status_code == 400 and "no such video" in missing.json()["detail"]
    started = c.post("/api/monitor", json={"source": " 0 ", "vlm": False}, headers=H).json()
    assert started["state"] == "watching" and started["problems"][0]["kind"] == "poor_view"
    assert control.started == ("0", False)
    assert c.post("/api/monitor", json={"source": "0"}, headers=H).status_code == 409
    control.jpeg = b"x"
    assert c.get("/api/live.jpg").content == b"x"
    assert c.delete("/api/monitor", headers=H).json()["state"] == "idle"


def test_other_websites_cannot_use_the_local_api(world):
    c = world.client()
    assert c.get("/api/incidents", headers={"Host": "evil.example"}).status_code == 400  # DNS rebinding
    assert c.post("/api/monitor", json={"source": "0"}).status_code == 403  # no custom header
    assert world.control.started is None


def test_every_api_route_needs_the_token_on_a_network(world):
    c = world.client(host="0.0.0.0", access_token=TOKEN)  # noqa: S104
    routes = [
        (method.upper(), path.format(incident_id="abc", alert_id=1))
        for path, methods in c.app.openapi()["paths"].items()
        for method in methods
    ]
    assert len(routes) >= 16
    for method, path in [*routes, ("GET", "/api/openapi.json")]:
        code = c.request(method, path, headers=H, json={}).status_code
        assert code == {"/healthz": 200, "/api/login": 422}.get(path, 401), (method, path)
    assert c.get("/healthz").json() == {"ok": True}
    login = c.post("/api/login", json={"token": TOKEN}, headers=H)
    cookie = login.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and TOKEN not in cookie
    assert c.get("/api/incidents/abc/keyframe").status_code == 200


def test_token_guessing_is_slowed(world):
    c = world.client(host="0.0.0.0", access_token=TOKEN)  # noqa: S104
    codes = [c.post("/api/login", json={"token": "é"}, headers=H).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
