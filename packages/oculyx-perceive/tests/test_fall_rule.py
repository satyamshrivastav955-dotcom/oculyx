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


FLOOR = (300, 260, 170, 60)


def run_tracks(frames, size=(360, 640)):
    """frames: list of (track_id, box) or None."""
    rule, found, ages = FallRule(), [], {}
    for i, item in enumerate(frames):
        frame, tracks = Frame("cam", i, i / FPS, np.zeros((*size, 3), np.uint8)), []
        if item:
            tid, (cx, cy, w, h) = item
            ages[tid] = ages.get(tid, 0) + 1
            det = Detection("person", 0.9, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
            tracks = [Track(tid, det, ages[tid], i / FPS)]
        found += rule.update(frame, tracks)
    return found


def test_fall_is_found_when_the_track_breaks_on_the_way_down():
    up, down = [(1, b) for b in standing(30)], [(2, FLOOR)] * 30
    (c,) = run_tracks(up + [None] * 3 + down)
    assert c.track_ids == (2,) and c.evidence["upright_height_px"] == 180


def test_a_new_person_lying_far_away_does_not_inherit_a_drop():
    far = [(2, (620, 100, 170, 60))] * 30
    assert all(c.track_ids != (2,) for c in run_tracks([(1, b) for b in standing(30)] + far))


def test_fall_from_sitting_on_the_floor():
    seated = [(300, 240, 180, 140)] * 20  # legs stretched out: never an upright box
    assert len(run(seated + [(260, 290, 300, 90)] * 30)) == 1


def test_someone_lying_still_all_along_does_not_trigger():
    assert run([(300, 260, 170, 60), (300, 263, 172, 58)] * 40) == []


def test_dropping_and_vanishing_inside_the_picture_triggers_once():
    drop = [(1, b) for b in [*standing(20), (300, 230, 100, 130), (300, 250, 120, 100)]]
    (c,) = run_tracks(drop + [None] * 40)
    assert c.evidence["ended"] == "vanished" and 0.9 <= c.ts_detect - 2.1 <= 1.2


def test_vanishing_without_a_drop_or_at_the_border_does_not_trigger():
    assert run_tracks([(1, b) for b in standing(20)] + [None] * 40) == []
    leaving = [(1, (20 + w / 2, y, w, h)) for y, w, h in [(200, 60, 180)] * 20 + [(250, 90, 100)]]
    leaving[-1] = (1, (45, 250, 90, 100))
    assert run_tracks(leaving + [None] * 40) == []


def towards_the_camera(seconds, still=30):
    """The outline moves down by a body length and keeps its shape: 60 wide, 180 high."""
    n = round(seconds * FPS)
    return (
        standing(20)
        + [(300, 200 + 180 * k / n, 60, 180) for k in range(1, n + 1)]
        + [(300, 380, 60, 180)] * still
    )


def test_a_fall_towards_the_camera_is_found_although_the_outline_stays_tall():
    (c,) = run(towards_the_camera(0.8))
    assert 1.8 <= c.ts_start <= 2.2 and c.ts_detect - 2.8 <= 1.0
    assert c.evidence["aspect"] < 0.5 and c.evidence["head_y"] == 290


def test_being_out_of_sight_during_the_fall_does_not_make_it_look_slow():
    up = [(1, b) for b in [*standing(20), (300, 260, 60, 180)]]
    (c,) = run_tracks(up + [None] * 14 + [(2, (300, 380, 60, 180))] * 20)
    assert c.evidence["ended"] == "still" and c.track_ids == (2,)


def test_vanishing_some_time_after_the_head_came_down_still_counts():
    """The detector may see one person on the floor as two for a while, and then only as the second."""
    falling = [(1, (300, 200 + 180 * k / 8, 60, 180)) for k in range(1, 9)]
    rolling = [(1, (300 + 60 * (k % 2), 380, 60, 180)) for k in range(12)]  # down, but not yet still
    (c,) = run_tracks([(1, b) for b in standing(20)] + falling + rolling + [None] * 20)
    assert c.evidence["ended"] == "vanished"


def test_walking_towards_the_camera_and_stopping_does_not_trigger():
    assert run(towards_the_camera(2.5)) == []


def test_bending_down_to_the_floor_does_not_trigger():
    crouched = [(300, 240, 80, 100)] * 30  # the head comes down by a bit more than half
    assert run(standing(20) + crouched + standing(20)) == []


def test_non_person_tracks_are_ignored():
    rule = FallRule()
    det = Detection("dog", 0.9, (0, 0, 100, 50))
    frame = Frame("cam", 0, 0.0, IMG)
    assert rule.update(frame, [Track(7, det, 99, 0.0)]) == []


def test_cooldown_prevents_repeat_alerts_for_one_event():
    boxes = standing(30) + [(300, 260, 170, 60)] * 120  # 12 s lying
    assert len(run(boxes, FallRule(FallConfig(cooldown_s=30)))) == 1
