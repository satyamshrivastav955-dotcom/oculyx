import numpy as np

from oculyx.core.types import Frame
from oculyx.perceive.view import ViewCheck

ROOM = np.random.default_rng(0).integers(40, 200, (48, 64, 3), np.uint8)
DARK, COVERED = np.full_like(ROOM, 3), np.full_like(ROOM, 90)


def watch(*parts):
    """(picture, seconds) pairs at 10 frames per second; returns the problem after each part."""
    check, t, out = ViewCheck(), 0, []
    for image, seconds in parts:
        for _ in range(seconds * 10):
            check.update(Frame("x", t, t / 10, image))
            t += 1
        out.append(check.problem)
    return out


def test_a_normal_room_is_fine():
    assert watch((ROOM, 30)) == [None]


def test_darkness_is_reported_once_it_lasts_and_cleared_when_it_ends():
    first, later, after = watch((DARK, 5), (DARK, 10), (ROOM, 2))
    assert first is None and "too dark" in later and after is None


def test_a_covered_lens_is_reported():
    assert "covered" in watch((ROOM, 5), (COVERED, 15))[-1]


def test_a_flickering_light_is_not_a_problem():
    assert watch(*[(DARK, 3), (ROOM, 3)] * 6)[-2:] == [None, None]
