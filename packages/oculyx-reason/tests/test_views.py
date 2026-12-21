import numpy as np
import pytest

from oculyx.core.types import Frame
from oculyx.reason.views import WHOLE, ViewConfig, build, expand, sample_evenly


def clip(n, size=(360, 640)):
    """Every picture is a different grey, with a blue left half."""
    out = []
    for i in range(n):
        image = np.full((*size, 3), i, np.uint8)
        image[:, : size[1] // 2] = (200, 0, 0)  # BGR
        out.append(Frame("x", i, i / 10, image))
    return out


def test_samples_cover_the_whole_clip():
    picked = [f.index for f in sample_evenly(clip(30), 16)]
    assert len(picked) == 16 and picked[0] == 0 and picked[-1] == 29
    assert max(b - a for a, b in zip(picked, picked[1:], strict=False)) <= 2
    assert len(sample_evenly(clip(5), 16)) == 5


@pytest.mark.parametrize("region", [(0.4, 0.4, 0.45, 0.6), (0.0, 0.9, 0.1, 1.0), (0.0, 0.0, 1.0, 1.0)])
def test_a_grown_region_contains_the_person_and_stays_inside(region):
    x1, y1, x2, y2 = expand(region)
    assert 0 <= x1 <= region[0] and region[2] <= x2 <= 1
    assert 0 <= y1 <= region[1] and region[3] <= y2 <= 1
    assert x2 - x1 >= 0.2 - 1e-9 and y2 - y1 >= 0.2 - 1e-9


def test_the_default_shows_sixteen_whole_pictures_in_colour_order_rgb():
    (video,) = build(clip(30, (720, 1280)), (0.4, 0.4, 0.5, 0.5), ViewConfig())
    assert video.shape == (16, 360, 640, 3)
    assert tuple(video[0, 0, 0]) == (0, 0, 200) and video[-1, 0, -1, 0] == 29


def test_an_odd_clip_is_made_even_and_a_small_one_is_not_enlarged():
    (video,) = build(clip(7, (120, 160)), None, ViewConfig())
    assert video.shape == (8, 120, 160, 3) and (video[-1] == video[-2]).all()


def test_close_views_show_the_person():
    right = (0.75, 0.4, 0.8, 0.6)
    (near,) = build(clip(16), right, ViewConfig("crop"))
    assert near.shape[2] < 640 and not (near == (0, 0, 200)).all(-1).any()  # no blue: only the right half
    room, person = build(clip(16), right, ViewConfig("foveated"))
    assert room.shape[2] == 320 and person.shape == near.shape
    (whole,) = build(clip(16), None, ViewConfig("crop"))  # without a region nothing is cut off
    assert whole.shape[1:3] == (252, 448) and WHOLE == (0, 0, 1, 1)
