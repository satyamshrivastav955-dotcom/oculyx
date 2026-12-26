import numpy as np

from oculyx.app.run import DOWN_BGR, WATCHED_BGR, draw
from oculyx.core.types import Detection, Frame, Track


def test_people_are_marked_yellow_and_red_while_down() -> None:
    image = np.zeros((480, 640, 3), np.uint8)
    boxes = {1: (50.0, 60.0, 110.0, 240.0), 2: (300.0, 380.0, 700.0, 500.0)}  # 2 reaches out of the picture
    tracks = [Track(n, Detection("person", 0.9, box), 5, 1.0) for n, box in boxes.items()]
    drawn = draw(Frame("cam", 0, 1.0, image), tracks, down={2})

    assert not image.any()  # the frame itself is also saved as evidence and must stay clean
    assert tuple(drawn[60, 55]) == WATCHED_BGR
    assert not drawn[150, 50].any()  # only the corners, so that they cover little
    assert tuple(drawn[440, 300]) == DOWN_BGR
    assert tuple(drawn[380, 500]) == DOWN_BGR
