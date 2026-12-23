import threading
import time
from contextlib import contextmanager

import cv2
import numpy as np
import pytest

from oculyx.alerts.policy import Kind
from oculyx.api.server import BadSource, MonitorBusy
from oculyx.app import service as service_module
from oculyx.app.health import QUIET_S, Health
from oculyx.app.service import MonitorService
from oculyx.core.config import OculyxConfig
from oculyx.core.shared import Shared
from oculyx.memory.store import EventStore
from oculyx.perceive.source import SourceError


class Nobody:
    name = "nobody"

    def detect(self, frame):
        return []

    def close(self):
        pass


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    yield s
    s.close()


@pytest.fixture
def make(store, tmp_path):
    made = []

    def build(detector=Nobody, reasoner=None, **kw):
        vision = Shared(reasoner) if reasoner else None
        made.append(MonitorService(store, tmp_path / "ev", Shared(detector), vision, OculyxConfig(), **kw))
        return made[-1]

    yield build
    for s in made:
        s.close()


def clip(path, frames=60, value=90):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 48))
    for i in range(frames):
        out.write(np.random.default_rng(i).integers(0, value + 1, (48, 64, 3), np.uint8))
    out.release()
    return str(path)


def until(condition, timeout_s=10):
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def wait_idle(service, timeout_s):
    return until(lambda: service.status()["state"] == "idle", timeout_s)


def test_runs_a_file_then_returns_to_idle_and_can_run_again(make, store, tmp_path):
    loads = []
    s = make(lambda: loads.append(1) or Nobody())
    for _ in range(2):
        s.start(clip(tmp_path / "a.mp4"), vlm=True)
        assert wait_idle(s, 20)
    status = s.status()
    assert status["error"] == "" and status["frames"] == 20 and len(loads) == 1
    assert status["fps"] == 10 and status["vlm"] is False  # there is no vision model here
    assert [x.status for x in store.sessions()] == ["complete", "complete"]
    assert s.live_jpeg() is None


def test_watching_begins_when_both_models_are_loaded(make, tmp_path):
    """Loading takes so much of the processor that pictures, and with them falls, would be missed."""
    order = []

    class Seen(Nobody):
        def detect(self, frame):
            order.append("picture")
            return []

    def vision_model():
        time.sleep(0.3)
        order.append("vision model")
        return Nobody()

    s = make(Seen, vision_model)
    s.start("replay:" + clip(tmp_path / "a.mp4", 9), vlm=True)
    assert s.status()["state"] == "loading"
    assert wait_idle(s, 10) and order[:2] == ["vision model", "picture"]


def test_a_vision_model_that_cannot_be_loaded_does_not_stop_watching(make, store, tmp_path):
    def broken():
        raise OSError("no weights")

    s = make(reasoner=broken)
    s.start(clip(tmp_path / "a.mp4"), vlm=True)
    assert wait_idle(s, 20) and s.status()["vision"] == "failed"
    assert [x.status for x in store.sessions()] == ["complete"]


def test_a_question_uses_the_vision_model_only_if_it_is_loaded(make, tmp_path):
    class Searches(Nobody):
        def matches(self, question, texts):
            if question == "broken":
                raise RuntimeError("cuda out of memory")
            return [float(question in t) for t in texts]

    s = make(reasoner=Searches)
    assert s.matches("chair", ["a chair"]) is None and s.status()["vision"] == "not loaded"
    s.start(clip(tmp_path / "a.mp4"), vlm=True)
    assert wait_idle(s, 20)
    assert s.matches("chair", ["a chair", "a bed"]) == [1.0, 0.0]
    assert s.matches("broken", ["a chair"]) is None  # the store's own word search answers instead
    assert make().matches("chair", ["a chair"]) is None


def test_a_computer_that_is_too_slow_says_so(make, tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "SLOW_S", 0.0)
    monkeypatch.setattr(service_module, "NUMBERS_EVERY_S", 0.1)

    class Slow(Nobody):
        def detect(self, frame):
            time.sleep(0.5)
            return []

    alerts = []
    s = make(Slow, raise_alert=alerts.append)
    s.start("replay:" + clip(tmp_path / "a.mp4", 300), vlm=False)
    assert until(lambda: s.check() or bool(alerts))
    assert alerts[0].kind == "too_slow" and "pictures a second" in alerts[0].body


def test_no_live_picture_while_evidence_is_finished(make, tmp_path, monkeypatch):
    s, seen = make(), []
    finishing = s._finishing
    monkeypatch.setattr(
        s, "_finishing", lambda: (finishing(), seen.append((s.status()["state"], s.live_jpeg())))
    )
    s.start(clip(tmp_path / "a.mp4"), vlm=False)
    assert wait_idle(s, 20) and seen == [("stopping", None)]


def test_stop_interrupts_and_a_second_start_is_refused(make, store, tmp_path):
    s = make()
    s.start("replay:" + clip(tmp_path / "long.mp4", 300), vlm=False)
    with pytest.raises(MonitorBusy):
        s.start("0", vlm=False)
    assert until(lambda: s.status()["state"] == "watching")
    s.stop()
    assert wait_idle(s, 5)
    assert all(x.status == "stopped" for x in store.sessions())


def test_a_replay_counts_as_a_camera_but_plays_once(make, store, tmp_path):
    s = make()
    s.start("replay:" + clip(tmp_path / "short.mp4", 9), vlm=False)
    assert wait_idle(s, 10)
    (session,) = store.sessions()
    assert (session.live, session.source, session.status) == (True, "replay of short.mp4", "complete")


def test_the_computer_stays_awake_only_while_a_camera_is_watched(make, tmp_path, monkeypatch):
    kept = []

    @contextmanager
    def awake(wanted):
        kept.append(wanted)
        yield
        kept.append("over")

    monkeypatch.setattr(service_module, "awake", awake)
    s = make()
    for source in ("replay:" + clip(tmp_path / "a.mp4", 9), clip(tmp_path / "b.mp4", 9)):
        s.start(source, vlm=False)
        assert wait_idle(s, 10)
    s.stop()
    assert s.status()["state"] == "idle"
    assert until(lambda: kept == [True, "over", False, "over"])


def test_a_wrong_source_is_refused_at_once(make, tmp_path):
    s = make()
    for bad, why in ((str(tmp_path / "missing.mp4"), "no such video"), ("file:///etc/passwd", "rtsp")):
        with pytest.raises(BadSource, match=why):
            s.start(bad, vlm=False)
    assert s.status()["state"] == "idle"


def test_a_failing_camera_run_is_restarted_and_reported(make, tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "FIRST_WAIT_S", 0.01)
    alerts, tries = [], []

    class Flaky(Nobody):
        def detect(self, frame):
            tries.append(1)
            if len(tries) < 3:
                raise RuntimeError("cuda: rtsp://admin:secret@10.0.0.5/live")
            return []

    s = make(Flaky, raise_alert=alerts.append)
    s.start("replay:" + clip(tmp_path / "a.mp4", 300), vlm=False)
    assert until(lambda: s.status()["state"] == "watching")
    assert s.status()["error"] == "" and s.status()["problems"] == []
    assert [a.kind for a in alerts] == ["monitor_failed"]  # once, not once per attempt
    assert "RuntimeError" in alerts[0].body and "secret" not in alerts[0].body


def test_a_camera_that_goes_silent_is_noticed_and_welcomed_back(make, tmp_path, monkeypatch):
    monkeypatch.setattr(service_module, "NO_PICTURE_S", 0.3)
    alerts, frozen = [], threading.Event()
    frozen.set()

    class Hangs(Nobody):
        def detect(self, frame):
            frozen.wait(5)
            return []

    s = make(Hangs, raise_alert=alerts.append)
    s.start("replay:" + clip(tmp_path / "a.mp4", 600), vlm=False)
    assert until(lambda: s.status()["state"] == "watching")
    frozen.clear()
    assert until(lambda: s.check() or bool(alerts))
    assert "No picture from the camera since" in s.status()["problems"][0]["text"]
    frozen.set()
    assert until(lambda: s.check() or not s.status()["problems"])
    assert [a.kind for a in alerts] == ["camera_lost", "camera_back"]


def test_stopping_does_not_announce_that_a_lost_camera_works_again(make, monkeypatch):
    monkeypatch.setattr(service_module, "NO_PICTURE_S", 0.2)

    def dead(*_, **__):
        raise SourceError("did not respond")

    monkeypatch.setattr(service_module, "monitor", dead)
    alerts = []
    s = make(raise_alert=alerts.append)
    s.start("rtsp://127.0.0.1:9/none", vlm=False)
    assert until(lambda: s.check() or bool(alerts))
    s.stop()
    assert wait_idle(s, 5)
    s.check()
    assert s.status()["problems"] == [] and [a.kind for a in alerts] == ["camera_lost"]


def test_problems_are_alerted_once_and_not_repeated_when_they_flicker():
    alerts, t = [], [1000.0]
    h = Health(alerts.append, now=lambda: t[0])
    h.report(Kind.POOR_VIEW, "dark")
    h.report(Kind.POOR_VIEW, "covered")
    assert [(p.text, p.since) for p in h.problems()] == [("covered", 1000.0)]
    h.report(Kind.POOR_VIEW, None)
    t[0] += 30
    h.report(Kind.POOR_VIEW, "dark")
    assert len(alerts) == 1 and h.problems()[0].since == 1030.0
    h.report(Kind.POOR_VIEW, None)
    t[0] += QUIET_S
    h.report(Kind.POOR_VIEW, "dark")
    assert [a.kind for a in alerts] == ["poor_view"] * 2


def test_a_problem_counts_once_it_has_lasted():
    alerts, t = [], [1000.0]
    h = Health(alerts.append, now=lambda: t[0])
    for text in ["dark"] * 9 + [None] + ["dark"] * 10:  # a flicker starts the count again
        h.report(Kind.POOR_VIEW, text, after_s=10)
        t[0] += 1
    assert h.problems() == [] and alerts == []
    h.report(Kind.POOR_VIEW, "dark", after_s=10)
    assert h.problems()[0].since == 1010.0 and len(alerts) == 1


def test_no_welcome_back_without_a_goodbye():
    alerts, t = [], [1000.0]
    h = Health(alerts.append, now=lambda: t[0])
    for _ in range(3):
        h.report(Kind.CAMERA_LOST, "No picture", began=t[0] - 10)
        t[0] += 5
        h.report(Kind.CAMERA_LOST, None)
        t[0] += 5
    assert [a.kind for a in alerts] == ["camera_lost", "camera_back"]
    assert "Nothing was seen for 15 seconds" in alerts[1].body
