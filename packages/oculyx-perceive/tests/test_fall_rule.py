import numpy as np

from oculyx.core.types import Detection, EventKind, Frame, Track
from oculyx.perceive.rules.fall import FallConfig, FallRule

FPS = 10
IMG = np.zeros((4, 4, 3), dtype=np.uint8)


def run(boxes_by_frame, rule=None):
    """boxes_by_frame: list of (cx, cy, w, h) or None per frame, for one person track."""
    rule = rule or FallRule()
    found = []
    for i, box in enumerate(boxes_by_frame):
        ts = i / FPS
        frame = Frame("cam", i, ts, IMG)
        tracks = []
        if box is not None:
            cx, cy, w, h = box
            det = Detection("person", 0.9, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
            tracks.append(Track(1, det, age=i + 1, ts=ts))
        found += rule.update(frame, tracks)
    return found


def standing(n):
    return [(300, 200, 60, 180)] * n


def test_standing_person_never_triggers():
    assert run(standing(100)) == []


def test_fall_then_lying_still_triggers_once():
    boxes = standing(30)
    # collapse over 0.6 s: height 180 -> 60, width 60 -> 170, centre moves down
    for k in range(1, 7):
        t = k / 6
        boxes.append((300, 200 + 60 * t, 60 + 110 * t, 180 - 120 * t))
    boxes += [(300, 260, 170, 60)] * 40  # lying still for 4 s
    found = run(boxes)
    assert len(found) == 1
    c = found[0]
    assert c.kind is EventKind.FALL
    assert 2.9 <= c.ts_start <= 3.2  # the drop began right after the 3 s of standing
    assert c.ts_detect > c.ts_start


def test_alert_delay_is_bounded():
    boxes = standing(30) + [(300, 260, 170, 60)] * 40
    (c,) = run(boxes)
    assert c.ts_detect - c.ts_start <= 2.5


def test_slow_deliberate_lying_down_does_not_trigger():
    boxes = standing(20)
    for k in range(1, 61):  # 6 s to lie down
        t = k / 60
        boxes.append((300, 200 + 60 * t, 60 + 110 * t, 180 - 120 * t))
    boxes += [(300, 260, 170, 60)] * 30
    assert run(boxes) == []


def test_sitting_down_keeps_box_upright_and_does_not_trigger():
    boxes = standing(30) + [(300, 230, 70, 110)] * 40  # shorter, still taller than wide
    assert run(boxes) == []


def test_lying_but_moving_does_not_trigger():
    boxes = standing(30)
    for k in range(1, 7):
        t = k / 6
        boxes.append((300, 200 + 60 * t, 60 + 110 * t, 180 - 120 * t))
    for i in range(40):  # keeps crawling sideways
        boxes.append((300 + 12 * i, 260, 170, 60))
    assert run(boxes) == []


def test_non_person_tracks_are_ignored():
    rule = FallRule()
    det = Detection("dog", 0.9, (0, 0, 100, 50))
    frame = Frame("cam", 0, 0.0, IMG)
    assert rule.update(frame, [Track(7, det, 99, 0.0)]) == []


def test_cooldown_prevents_repeat_alerts_for_one_event():
    boxes = standing(30) + [(300, 260, 170, 60)] * 120  # 12 s lying
    assert len(run(boxes, FallRule(FallConfig(cooldown_s=30)))) == 1
