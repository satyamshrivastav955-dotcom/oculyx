from pathlib import Path

import pytest

from oculyx.bench import report
from oculyx.bench.schema import ClipRecord, Prediction
from oculyx.bench.whole_clips import held, interval, score
from oculyx.core.types import Detection

BOX = Detection("person", 0.9, (0.0, 0.0, 10.0, 20.0))


class _Rule:
    """Finds something once a clip lasts for four seconds."""

    def seen(self, clip):
        return type("Seen", (), {"rows": [(i / 10, [BOX]) for i in range(int(clip.duration_s * 10))]})

    def replay(self, clip, rows):
        return [(None, [], ["found"] if ts == pytest.approx(4.0) else []) for ts, _ in rows]


class _System:
    def __init__(self, answers):
        self.rule, self.answers, self.log = _Rule(), answers, []

    def process_clip(self, clip):
        self.log += [{"verdict": v} for _, v in self.answers]
        return [Prediction("fall", t) for t, v in self.answers if v != "rejected"]

    def stats(self):
        return {"assessments": self.log}


def clip(shows="Fall", seconds=3.0):
    conditions = {"shows": shows, "person": "P01", "recording": "1"}
    return ClipRecord("FALL__1", Path("1.mp4"), 10, seconds, "hare", (), conditions)


def test_an_alarm_may_come_until_two_seconds_after_the_clip():
    row = score(clip(), _System([(1.0, "rejected"), (4.9, "unconfirmed"), (5.1, "confirmed")]))
    assert row["alarms"] == [[4.9, "unconfirmed"]] and row["rule"] == 3


def test_holding_the_last_picture_only_adds_time():
    rows = [(0.0, []), (0.1, [BOX]), (0.2, [BOX])]
    longer = held(rows, 0.5)
    assert longer[:3] == rows and len(longer) == 8
    assert longer[-1] == (pytest.approx(0.7), [BOX])
    assert score(clip(seconds=3.0), _System([]))["rule_held"] == 1  # the rule needs until 4.0 s
    assert score(clip(seconds=1.0), _System([]))["rule_held"] == 0


def made(person, alarms, shows="Fall", rule=1):
    return {"clip": "x", "shows": shows, "person": person, "recording": "7", "duration_s": 60.0,
            "alarms": [[1.0, a] for a in alarms], "rule": rule, "rule_held": 1}  # fmt: skip


def test_the_interval_counts_people_and_not_clips():
    """Forty clips of two people who are always and never found say nothing about a third person."""
    assert interval([made("A", ["confirmed"])] * 20 + [made("B", [])] * 20) == (0.0, 1.0)
    low, high = interval([made(str(i), ["confirmed"] if i % 2 else []) for i in range(40)])
    assert 0.3 < low < 0.5 < high < 0.7


def test_the_table_shows_every_kind_of_clip():
    clips = [made("A", ["confirmed", "confirmed"]), made("", []), made("B", ["unconfirmed"], "NGD")]
    env = {"git": "abc", "timestamp_utc": "now", "hardware": {}}
    doc = {"schema": "oculyx.whole-clips/1", "suite": "s", "system": "x", "env": env, "after_s": 2.0}
    text = report.render({**doc, "found_ci95": [0.1, 0.9], "clips": clips})
    assert "| **A fall** | 2 | 1 | 0 | 2 | 2 |" in text
    assert "| Getting down | 1 | 1 | 1 | 1 | 1 |" in text
    assert "Falls found: 1 of 2, 0.50 [0.10-0.90]. With a second alarm in the same clip: 1." in text
    assert "| Person who falls | A | not named |" in text and "| Found | 1 of 1 | 0 of 1 |" in text
