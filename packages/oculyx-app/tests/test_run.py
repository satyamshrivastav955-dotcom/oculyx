"""The whole loop with a scripted detector and reasoner: real rule, tracker, timeline and database."""

import numpy as np
import pytest

from oculyx.app.cli import main
from oculyx.app.run import monitor
from oculyx.core.types import Assessment, Detection, Frame, Severity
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

    def __init__(self, boxes, fail=None):
        self.boxes, self.fail = boxes, fail

    def frames(self):
        for i, _ in enumerate(self.boxes):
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

    def __init__(self, confirmed=True, error=None):
        self.confirmed, self.error, self.clips = confirmed, error, []

    def assess(self, candidate, clip):
        self.clips.append(clip)
        if self.error:
            raise self.error
        return Assessment(self.confirmed, "A person falls.", Severity.CRITICAL, 0.9)

    def close(self):
        pass


@pytest.fixture
def store(tmp_path):
    s = EventStore(tmp_path / "e.db")
    yield s
    s.close()


def go(store, tmp_path, make, boxes=None, fail=None):
    boxes = boxes or script()
    pipe = PerceivePipeline(Scripted(boxes), IoUTracker(), [FallRule()], buffer_s=8)
    return monitor(
        Source(boxes, fail), pipe, store, tmp_path / "ev", make, notify=lambda _: None, now=lambda: NOW
    )


def test_fall_recovery_evidence_and_answers(store, tmp_path):
    vlm = Reasoner()
    report = go(store, tmp_path, lambda: vlm)
    assert (report.incidents, report.ended) == (1, "complete")
    (r,) = store.incidents()
    assert (r.verification, r.outcome, r.description) == ("confirmed", "recovered", "A person falls.")
    assert 2.8 <= r.ts_start <= 3.2 and 7.4 <= r.outcome_ts <= 7.8
    assert vlm.clips[0][0].ts < r.ts_start < r.ts_detect < vlm.clips[0][-1].ts
    assert (tmp_path / "ev" / r.keyframe).stat().st_size and (tmp_path / "ev" / r.clip).stat().st_size
    after = ask(store, "What happened after the person fell?", NOW + 20).text
    assert "upright again" in after


@pytest.mark.parametrize(
    ("make", "note"),
    [
        (None, "off"),
        (lambda: Reasoner(confirmed=None), ""),
        (lambda: Reasoner(error=RuntimeError("boom")), "failed: RuntimeError"),
        (lambda: (_ for _ in ()).throw(OSError("no weights")), "failed to load: OSError"),
    ],
)
def test_any_reasoner_problem_keeps_the_incident(store, tmp_path, make, note):
    go(store, tmp_path, make, script(recovers=False))
    (r,) = store.incidents()
    assert (r.verification, r.outcome) == ("unconfirmed", "down") and note in r.note and r.keyframe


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


def test_cli_errors_are_messages(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(f"[storage]\ndata_dir = '{(tmp_path / 'd').as_posix()}'\n", encoding="utf-8")
    assert main(["--config", str(cfg), "ask", "did", "anyone", "fall?"]) == 0
    assert "Nothing has been monitored" in capsys.readouterr().out
    assert main(["--config", str(cfg), "run", "--source", str(tmp_path / "no.mp4")]) == 1
    assert "no such video" in capsys.readouterr().err
