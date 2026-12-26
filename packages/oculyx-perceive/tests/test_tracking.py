import numpy as np

from oculyx.core.types import Detection
from oculyx.perceive.tracking import IoUTracker, iou_matrix


def det(x, y, w=40, h=100, score=0.9):
    return Detection("person", score, (x, y, x + w, y + h))


def test_iou_matrix_basics():
    a = np.array([[0, 0, 10, 10]], dtype=float)
    b = np.array([[0, 0, 10, 10], [5, 5, 15, 15], [20, 20, 30, 30]], dtype=float)
    m = iou_matrix(a, b)
    assert m[0, 0] == 1.0
    assert abs(m[0, 1] - 25 / 175) < 1e-6
    assert m[0, 2] == 0.0
    assert iou_matrix(np.zeros((0, 4)), b).shape == (0, 3)


def test_walking_person_keeps_one_id():
    tr = IoUTracker()
    ids = set()
    for i in range(30):
        for t in tr.update([det(100 + 5 * i, 50)], i / 10):
            ids.add(t.track_id)
    assert ids == {1}


def test_two_people_get_two_stable_ids():
    tr = IoUTracker()
    seen = {}
    for i in range(20):
        out = tr.update([det(50 + 2 * i, 50), det(400 - 2 * i, 60)], i / 10)
        for t in out:
            seen.setdefault(t.track_id, []).append(t.detection.box[0])
    assert len(seen) == 2
    left, right = sorted(seen.values(), key=lambda xs: xs[0])
    assert left[-1] < right[-1]  # they never swapped


def test_short_occlusion_keeps_the_id():
    tr = IoUTracker(max_lost_s=2.0)
    first = None
    for i in range(10):
        out = tr.update([det(100 + 5 * i, 50)], i / 10)
        first = first or (out[0].track_id if out else None)
    for i in range(10, 15):  # hidden for 0.5 s
        tr.update([], i / 10)
    out = tr.update([det(100 + 5 * 15, 50)], 1.5)
    assert out and out[0].track_id == first


def test_low_confidence_detection_rescues_existing_track_but_never_starts_one():
    tr = IoUTracker()
    for i in range(5):
        tr.update([det(100, 50)], i / 10)
    out = tr.update([det(102, 52, score=0.3)], 0.5)  # falling person scores low
    assert [t.track_id for t in out] == [1]
    fresh = IoUTracker()
    for i in range(5):
        assert fresh.update([det(100, 50, score=0.3)], i / 10) == []


def test_lost_track_expires():
    tr = IoUTracker(max_lost_s=1.0)
    for i in range(5):
        tr.update([det(100, 50)], i / 10)
    tr.update([], 2.0)
    out = []
    for i in range(3):
        out = tr.update([det(100, 50)], 2.1 + i / 10)
    assert out and out[0].track_id == 2


def test_box_shape_change_during_fall_keeps_id():
    tr = IoUTracker()
    for i in range(10):
        tr.update([det(200, 100, 60, 180)], i / 10)
    ids = set()
    for k in range(1, 7):  # collapse: tall box becomes wide over 0.6 s
        t = k / 6
        x, y, w, h = 200 - 50 * t, 100 + 120 * t, 60 + 110 * t, 180 - 120 * t
        for tr_ in tr.update([Detection("person", 0.6, (x, y, x + w, y + h))], 1.0 + k / 10):
            ids.add(tr_.track_id)
    assert ids == {1}


def test_the_points_of_the_body_stay_with_their_person():
    tr = IoUTracker()
    for i in range(6):
        bodies = [np.full((17, 3), i, np.float32), np.full((17, 3), 100 + i, np.float32)]
        boxes = [(100 + 5 * i, 50, 140 + 5 * i, 150), (400, 50, 440, 150)]
        found = [Detection("person", 0.9, b, p) for b, p in zip(boxes, bodies, strict=True)]
        out = tr.update(found[:: 1 if i % 2 else -1], i / 10)
    assert {t.detection.box[0]: t.detection.points[0, 0] for t in out} == {125.0: 5.0, 400.0: 105.0}
    (plain,) = IoUTracker(min_hits=1).update([det(1, 1)], 0.0)
    assert plain.detection.points is None
