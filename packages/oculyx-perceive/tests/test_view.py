import numpy as np

from oculyx.perceive.view import view_problem

ROOM = np.random.default_rng(0).integers(40, 200, (48, 64, 3), np.uint8)


def test_a_view_in_which_nobody_could_be_seen_is_named():
    assert view_problem(ROOM) is None
    assert "too dark" in view_problem(np.full_like(ROOM, 3))
    assert "covered" in view_problem(np.full_like(ROOM, 90))


def test_little_light_is_called_dark_and_not_covered():
    assert view_problem(ROOM // 4) is None  # falls are still found
    assert "too dark" in view_problem(ROOM // 8)
