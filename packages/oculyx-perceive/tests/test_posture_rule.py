"""The rule around the network, with a stand-in for it, and the shipped network on simple movements."""

import numpy as np
import pytest

from oculyx.core.types import Detection, EventKind, Frame, Track
from oculyx.perceive.rules.posture import STEP_S, STEPS, PostureNet, PostureRule, _Moment, window

IMG = np.zeros((480, 640, 3), np.uint8)
# x and y of the 17 points of somebody standing, as shares of their height, from the middle of the hips
BODY = np.array([
    (0, -.45), (.02, -.47), (-.02, -.47), (.04, -.45), (-.04, -.45), (.1, -.33), (-.1, -.33), (.13, -.17),
    (-.13, -.17), (.13, -.02), (-.13, -.02), (.06, 0), (-.06, 0), (.06, .24), (-.06, .24),
    (.06, .47), (-.06, .47),
])  # fmt: skip


def body(tilt=0.0, x=300.0, y=250.0, size=200.0, sure=0.9):
    """Box and points of somebody tilted by so many degrees; 90 is lying."""
    a = np.radians(tilt)
    turned = BODY @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]) * size + (x, y)
    points = np.c_[turned, np.full(17, sure)].astype(np.float32)
    x1, y1 = turned.min(0) - 0.03 * size
    x2, y2 = turned.max(0) + 0.03 * size
    return Detection("person", 0.9, (float(x1), float(y1), float(x2), float(y2)), points)


def fall(before=30, during=6, after=30):
    tilts = [0.0] * before + [90.0 * (k + 1) / during for k in range(during)] + [90.0] * after
    return [body(t, y=250 + 90 * min(t / 90, 1)) for t in tilts]


class Says:
    """A network that looks at nothing but the height of the hips at the end."""

    def __init__(self, scores=None):
        self.scores, self.seen = scores, []

    def score(self, w):
        self.seen.append(w)
        return self.scores[len(self.seen) - 1] if self.scores else 0.9


def run(people, rule, fps=10.0, track=lambda i: 1):
    found = []
    for i, d in enumerate(people):
        ts = i / fps
        tracks = [] if d is None else [Track(track(i), d, i + 1, ts)]
        found += rule.update(Frame("cam", i, ts, IMG), tracks)
    return found


def test_the_score_must_stay_high_before_anything_is_reported():
    scores = [0.0] * 10 + [0.9, 0.9, 0.1] + [0.9] * 20
    (c,) = run([body()] * 37, PostureRule(net=Says(scores)))
    # The first five pictures are not judged. The score is high for good from the 18th.
    assert c.ts_detect == pytest.approx(2.0) and c.ts_start == pytest.approx(0.7)
    assert c.kind is EventKind.FALL and c.confidence == 0.9 and c.track_ids == (1,)
    assert c.evidence["rule"] == "posture-v1" and c.evidence["ended"] == "posture"


def test_a_long_fall_is_reported_again_only_after_a_pause():
    found = run([body()] * 200, PostureRule(net=Says()))
    assert np.diff([c.ts_detect for c in found]) == pytest.approx([8.0, 8.0], abs=0.11)


def test_people_without_points_are_left_to_the_other_rule():
    plain = Detection("person", 0.9, (10, 10, 60, 200))
    assert run([plain] * 50, PostureRule(net=Says())) == []


def test_the_evidence_shows_where_and_how_tall_they_were():
    (c,) = run(fall(), PostureRule(net=Says([0.0] * 40 + [0.9] * 60)))
    x1, y1, x2, y2 = c.evidence["region"]
    lying = fall()[-1].box
    assert x1 * 640 <= lying[0] + 1 and x2 * 640 >= lying[2] - 1 and y2 * 480 >= lying[3] - 1
    assert y1 * 480 < 170 and 180 < c.evidence["upright_height_px"] < 210  # it covers them standing as well
    assert c.evidence["aspect"] > 2 and c.evidence["head_y"] > 240


def test_a_region_stays_inside_the_picture():
    (c,) = run([body(x=5, y=30)] * 12, PostureRule(net=Says()))
    assert c.evidence["region"][:2] == (0.0, 0.0) and 0 < c.evidence["region"][2] < 1


def test_a_track_that_breaks_during_the_fall_is_continued():
    net = Says([0.0] * 100)
    people = fall()
    people[33:36] = [None] * 3
    run(people, PostureRule(net=net), track=lambda i: 1 if i < 33 else 2)
    first_of_new = net.seen[29]  # 29 were judged before: pictures 5 to 33
    assert np.abs(first_of_new[:20, 34:]).sum() > 0  # it still knows how they stood

    net = Says([0.0] * 100)
    people = [body()] * 33 + [None] * 3 + [body(x=590, size=60)] * 20  # somebody else, far away
    run(people, PostureRule(net=net), track=lambda i: 1 if i < 33 else 2)
    assert np.abs(net.seen[29][:20]).sum() == 0


def test_somebody_gone_for_long_is_forgotten():
    rule = PostureRule(net=Says())
    run([body()] * 20 + [None] * 90, rule)
    assert not rule._history and not rule._since and not rule._last_emit


@pytest.mark.parametrize("fps", [10, 5, 3])
def test_a_window_is_the_same_wherever_and_however_large_somebody_is(fps):
    def seen(**where):
        n = round(3 * fps) + 1
        return [
            _Moment(i / fps, np.array(d.box), d.points)
            for i, d in enumerate(body(20.0 * i / n, **where) for i in range(n))
        ]

    near, far = window(seen()), window(seen(x=100, y=400, size=50))
    assert near.shape == (STEPS, 51) and np.abs(near - far).max() < 1e-4
    known = (near[:, 34:] > 0).all(1)
    assert known.all()  # a slower computer has fewer pictures, but no gaps


def test_a_window_is_empty_where_nobody_was_seen():
    d = body()
    w = window([_Moment(t, np.array(d.box), d.points) for t in (0.0, 0.1, 0.2, 2.0, 2.1)])
    known = (w[:, 34:] > 0).all(1)
    ago = np.arange(STEPS - 1, -1, -1) * STEP_S
    assert known[ago < 0.15].all() and not known[(ago > 0.25) & (ago < 1.75)].any()


def test_the_shipped_network_knows_a_simple_fall_from_standing():
    net = PostureNet()
    assert net.name == PostureRule.name
    assert run([body()] * 100, PostureRule()) == []
    found = run(fall(after=40), PostureRule())
    assert found and 3.0 <= found[0].ts_detect <= 5.0
