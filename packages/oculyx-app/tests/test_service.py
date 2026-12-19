import cv2
import numpy as np
import pytest

from oculyx.api.server import MonitorBusy
from oculyx.app.service import MonitorService, wait_idle
from oculyx.memory.store import EventStore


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


def clip(path, frames=60):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 48))
    for _ in range(frames):
        out.write(np.zeros((48, 64, 3), np.uint8))
    out.release()
    return str(path)


def test_runs_a_file_then_returns_to_idle_and_can_run_again(store, tmp_path):
    loads = []
    s = MonitorService(store, tmp_path, lambda: loads.append(1) or Nobody(), None)
    for _ in range(2):
        s.start(clip(tmp_path / "a.mp4"), vlm=False)
        assert wait_idle(s, 20)
    status = s.status()
    assert status["error"] == "" and status["frames"] == 20 and len(loads) == 1
    assert [x.status for x in store.sessions()] == ["complete", "complete"]
    assert s.live_jpeg() is None
    s.close()


def test_no_live_picture_while_evidence_is_finished(store, tmp_path, monkeypatch):
    s, seen = MonitorService(store, tmp_path, Nobody, None), []
    finishing = s._finishing
    monkeypatch.setattr(
        s, "_finishing", lambda: (finishing(), seen.append((s.status()["state"], s.live_jpeg())))
    )
    s.start(clip(tmp_path / "a.mp4"), vlm=False)
    assert wait_idle(s, 20) and seen == [("stopping", None)]
    s.close()


def test_stop_interrupts_and_a_second_start_is_refused(store, tmp_path):
    s = MonitorService(store, tmp_path, Nobody, None)
    s.start(clip(tmp_path / "long.mp4", 3000), vlm=False)
    with pytest.raises(MonitorBusy):
        s.start("0", vlm=False)
    s.stop()
    assert wait_idle(s, 20)
    assert all(x.status == "stopped" for x in store.sessions())
    s.close()


def test_errors_are_reported_without_the_camera_password(store, tmp_path):
    s = MonitorService(store, tmp_path, Nobody, None)
    s.start(str(tmp_path / "missing.mp4"), vlm=False)
    assert wait_idle(s, 20) and "no such video" in s.status()["error"]

    def broken():
        raise RuntimeError("cuda")

    s = MonitorService(store, tmp_path, broken, None)
    s.start("rtsp://admin:secret@10.0.0.5/live", vlm=False)
    assert wait_idle(s, 20)
    assert "RuntimeError" in s.status()["error"] and "secret" not in str(s.status())
