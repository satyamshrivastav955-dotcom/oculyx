"""The whole loop with a scripted detector and reasoner: real rule, tracker, timeline and database."""

import signal
import socket
import sqlite3
import threading
import time

import numpy as np
import pytest
import uvicorn

from oculyx.api import server
from oculyx.app.cli import main
from oculyx.app.run import load_vision, monitor
from oculyx.app.service import MonitorService
from oculyx.core.config import VisionConfig
from oculyx.core.shared import Shared
from oculyx.core.types import Assessment, Detection, Frame
from oculyx.memory.ask import ask
from oculyx.memory.store import EventStore
from oculyx.perceive.pipeline import PerceivePipeline
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.source import SourceError
from oculyx.perceive.tracking import IoUTracker

NOW = 1_800_000_000.0
STAND, LIE = (300, 200, 60, 180), (300, 260, 170, 60)


def script(recovers=True):
    fall = [(300, 200 + 10 * k, 60 + 18 * k, 180 - 20 * k) for k in range(1, 7)]
    return [STAND] * 30 + fall + [LIE] * 40 + ([STAND] * 30 if recovers else [])


class Source:
    live, name, target_fps, reconnects, ended = False, "test.mp4", 10.0, 0, "complete"

    def __init__(self, boxes, fail=None, before=None):
        self.boxes, self.fail, self.before = boxes, fail, before or {}

    def frames(self):
        for i, _ in enumerate(self.boxes):
            self.before.get(i, lambda: None)()
            yield Frame("t", i, i / 10, np.full((360, 640, 3), 90, np.uint8))
        if self.fail:
            raise self.fail


class Scripted:
    name = "scripted"

    def __init__(self, boxes):
        self.boxes = boxes

    def detect(self, frame):
        cx, cy, w, h = self.boxes[frame.index]
        return [Detection("person", 0.9, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))]

    def close(self):
        pass


class Reasoner:
    name = "fake-vlm"

    def __init__(self, probability=0.95, error=None, on_assess=lambda: None, on_describe=lambda: None):
        self.probability, self.error, self.clips = probability, error, []
        self.on_assess, self.on_describe = on_assess, on_describe

    def assess(self, candidate, clip):
        self.clips.append(clip)
        self.on_assess()
        if self.error:
            raise self.error
        return Assessment(self.probability, self.name)

    def describe(self, clip):
        self.on_describe()
        return "A person falls."

    def close(self):
        pass


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    yield s
    s.close()


VISION = VisionConfig(confirm_from=0.8, reject_below=0.3)


def go(store, tmp_path, make, boxes=None, fail=None, live=False, on_finishing=None, before=None):
    boxes = boxes or script()
    source = Source(boxes, fail, before)
    source.live = live
    pipe = PerceivePipeline(Scripted(boxes), IoUTracker(), [FallRule()], buffer_s=8)
    vlm = Shared(make) if make else None
    load_vision(vlm)
    quiet = {"notify": lambda _: None, "now": lambda: NOW, "on_finishing": on_finishing}
    return monitor(source, pipe, store, tmp_path / "ev", vlm, vision=VISION, **quiet)


def test_fall_recovery_evidence_and_answers(store, tmp_path):
    seen = []
    vlm = Reasoner(on_describe=lambda: seen.append(store.incidents()[0].verification))
    report = go(store, tmp_path, lambda: vlm)
    assert (report.incidents, report.ended) == (1, "complete")
    (r,) = store.incidents()
    assert (r.verification, r.outcome, r.description) == ("confirmed", "recovered", "A person falls.")
    assert r.probability == 0.95 and seen == ["confirmed"]  # an alert does not wait for the description
    assert 2.8 <= r.ts_start <= 3.2 and 7.4 <= r.outcome_ts <= 7.8
    assert vlm.clips[0][0].ts < r.ts_start < r.ts_detect < vlm.clips[0][-1].ts
    assert (tmp_path / "ev" / r.keyframe).stat().st_size and (tmp_path / "ev" / r.clip).stat().st_size
    after = ask(store, "What happened after the person fell?", NOW + 20).text
    assert "upright again" in after


@pytest.mark.parametrize(
    ("make", "note"),
    [
        (None, "off"),
        (lambda: Reasoner(probability=None), "not sure"),
        (lambda: Reasoner(probability=0.5), "not sure"),
        (lambda: Reasoner(error=RuntimeError("boom")), "failed: RuntimeError"),
        (lambda: (_ for _ in ()).throw(OSError("no weights")), "failed to load: OSError"),
    ],
)
def test_any_reasoner_problem_keeps_the_incident(store, tmp_path, make, note):
    go(store, tmp_path, make, script(recovers=False))
    (r,) = store.incidents()
    assert (r.verification, r.outcome) == ("unconfirmed", "down") and note in r.note and r.keyframe


def test_more_falls_than_the_vision_model_can_check_are_all_kept(store, tmp_path):
    may_answer = threading.Event()
    vlm = Reasoner(on_assess=may_answer.wait)
    go(store, tmp_path, lambda: vlm, script() * 8, live=True, on_finishing=may_answer.set)
    late = [r for r in store.incidents() if r.note == "too many incidents at once"]
    assert late and all(r.verification == "unconfirmed" for r in late)  # so they are alerted
    assert len(late) + sum(r.verification == "confirmed" for r in store.incidents()) == 8


def test_the_verdict_does_not_wait_for_the_clip(store, tmp_path):
    seen = []
    vlm = Reasoner(on_assess=lambda: seen.append(store.incidents()[0]))
    go(store, tmp_path, lambda: vlm)
    assert seen[0].keyframe and seen[0].clip is None and store.incidents()[0].clip


def test_deleting_an_incident_during_its_check_leaves_nothing_behind(store, tmp_path):
    vlm = Reasoner(on_assess=lambda: store.delete_incident(store.incidents()[0].id, tmp_path / "ev"))
    go(store, tmp_path, lambda: vlm)
    assert store.incidents() == [] and list((tmp_path / "ev").iterdir()) == []


def test_the_vision_model_can_reject(store, tmp_path):
    go(store, tmp_path, lambda: Reasoner(probability=0.1))
    assert store.incidents()[0].verification == "rejected" and store.incidents()[0].dismissed


def test_someone_can_fall_out_of_the_bed_that_they_lay_down_on(store, tmp_path):
    lie_down = [(300, 200 - 4 * k, 60 + 18 * k, 180 - 20 * k) for k in range(1, 7)]
    roll_off = [(300, 176 + 20 * k, 170, 60) for k in range(6)]
    boxes = [STAND] * 30 + lie_down + [roll_off[0]] * 90 + roll_off + [roll_off[-1]] * 30
    answers = iter([0.1, 0.95])
    vlm = Reasoner(on_assess=lambda: setattr(vlm, "probability", next(answers)))

    def judged():
        while store.incidents()[0].verification == "pending":
            time.sleep(0.01)

    go(store, tmp_path, lambda: vlm, boxes, before={100: judged})
    floor, bed = store.incidents()  # the newest first
    assert (bed.verification, floor.verification) == ("rejected", "confirmed") and bed.person == floor.person
    assert 12.0 <= floor.ts_start <= 13.0


def test_a_vision_model_that_fails_to_load_is_tried_again(store, tmp_path):
    tries = []

    def make():
        tries.append(1)
        if len(tries) == 1:
            raise OSError("the GPU was busy")
        return Reasoner()

    go(store, tmp_path, make)
    assert store.incidents()[0].verification == "confirmed"


@pytest.mark.parametrize(
    ("fail", "status"), [(SourceError("gone"), "source lost"), (KeyboardInterrupt(), "stopped")]
)
def test_interruption_right_after_a_fall_still_saves_it(store, tmp_path, fail, status):
    boxes = script(recovers=False)[:47]  # ends just after the trigger, before the clip is complete
    if isinstance(fail, SourceError):
        with pytest.raises(SourceError):
            go(store, tmp_path, Reasoner, boxes, fail)
    else:
        go(store, tmp_path, Reasoner, boxes, fail)
    (r,) = store.incidents()
    assert r.verification == "confirmed" and r.clip
    assert store.sessions()[0].status == status


def test_a_session_begins_with_the_first_picture(store, tmp_path):
    class Slow(Source):
        def frames(self):
            clock[0] += 7  # connecting to a camera takes a while
            yield from super().frames()

    clock = [NOW]
    boxes = script()
    pipe = PerceivePipeline(Scripted(boxes), IoUTracker(), [FallRule()], buffer_s=8)
    monitor(Slow(boxes), pipe, store, tmp_path / "ev", now=lambda: clock[0], notify=lambda _: None)
    assert store.sessions()[0].started == NOW + 7
    (r,) = store.incidents()
    assert r.wall == pytest.approx(NOW + 7 + r.ts_start)


def test_a_source_without_pictures_leaves_no_session(store, tmp_path):
    pipe = PerceivePipeline(Scripted([]), IoUTracker(), [])
    for fail in (None, SourceError("no answer")):
        with pytest.raises(SourceError):
            monitor(Source([], fail), pipe, store, tmp_path / "ev")
    assert store.sessions() == []


def test_cli_errors_are_messages(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[storage]\ndata_dir = '{(tmp_path / 'd').as_posix()}'\n", encoding="utf-8")
    assert main(["--config", str(cfg), "ask", "did", "anyone", "fall?"]) == 0
    assert "Nothing has been monitored" in capsys.readouterr().out
    assert main(["--config", str(cfg), "run", "--source", str(tmp_path / "no.mp4")]) == 1
    assert "no such video" in capsys.readouterr().err
    assert main(["--config", str(cfg), "alerts", "test"]) == 1
    assert "dashboard only" in capsys.readouterr().out


def test_cli_answers_with_the_saved_files(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[storage]\ndata_dir = '{tmp_path.as_posix()}'\n", encoding="utf-8")
    store = EventStore(tmp_path / "events" / "oculyx.db")
    go(store, tmp_path / "events", Reasoner)
    (r,) = store.incidents()
    store.close()
    assert main(["--config", str(cfg), "ask", "did", "anyone", "fall", "near", "a", "door?"]) == 0
    out = capsys.readouterr().out
    assert 'No description fits "door"' in out and "in test.mp4: person 1 appeared to fall" in out
    assert out.count(str(tmp_path / "events" / "evidence")) == 2 and r.keyframe in out and r.clip in out


def test_cli_never_prints_a_token_from_a_bad_settings_file(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[api]\nhost = '0.0.0.0'\naccess_token = 'short-secret'\n", encoding="utf-8")
    assert main(["--config", str(cfg), "ask", "x"]) == 1
    err = capsys.readouterr().err
    assert "at least 24 characters" in err and "short-secret" not in err


def test_cli_explains_a_settings_file_with_a_typing_mistake(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[api]\nport 8780\n", encoding="utf-8")
    assert main(["--config", str(cfg), "ask", "x"]) == 1
    assert "line 2" in capsys.readouterr().err


@pytest.fixture
def serving(tmp_path, monkeypatch):
    """Settings for `serve` with a port that is taken as long as the returned socket is open."""
    (tmp_path / "index.html").touch()
    monkeypatch.setattr(server, "STATIC", tmp_path)
    with socket.create_server(("127.0.0.1", 0)) as other:
        cfg = tmp_path / "c.toml"
        text = f"[api]\nport = {other.getsockname()[1]}\n[storage]\ndata_dir = '{tmp_path.as_posix()}'\n"
        cfg.write_text(text, encoding="utf-8")
        yield ["--config", str(cfg), "serve"], other


def test_cli_does_not_send_anyone_to_another_program_on_the_same_port(serving, capsys):
    command, other = serving
    assert main(command) == 1
    shown = capsys.readouterr()
    assert f"127.0.0.1:{other.getsockname()[1]}" in shown.err and "http://" not in shown.out


def test_cli_finishes_its_work_when_a_service_manager_stops_it(serving, monkeypatch):
    command, other = serving
    other.close()
    closed, close = [], MonitorService.close
    monkeypatch.setattr(MonitorService, "close", lambda self: (closed.append(1), close(self)))
    # The web server ends by itself, and then repeats the signal that ended it.
    monkeypatch.setattr(uvicorn.Server, "run", lambda *_, **__: signal.raise_signal(signal.SIGTERM))
    before = signal.getsignal(signal.SIGTERM)
    assert main(command) == 0 and closed == [1]
    assert signal.getsignal(signal.SIGTERM) is before


def test_cli_upgrades_an_old_store(tmp_path, capsys):
    (tmp_path / "events").mkdir()
    db = sqlite3.connect(tmp_path / "events" / "oculyx.db")
    db.executescript(
        "CREATE TABLE incidents (id TEXT); CREATE TABLE sessions (id INTEGER); PRAGMA user_version=1;"
    )
    db.close()
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[storage]\ndata_dir = '{tmp_path.as_posix()}'\n", encoding="utf-8")
    assert main(["--config", str(cfg), "ask", "x"]) == 1
    assert "oculyx db upgrade" in capsys.readouterr().err
    assert main(["--config", str(cfg), "db", "upgrade"]) == 0
    assert "v1.bak" in capsys.readouterr().out
    assert main(["--config", str(cfg), "db", "upgrade"]) == 0
    assert "up to date" in capsys.readouterr().out
