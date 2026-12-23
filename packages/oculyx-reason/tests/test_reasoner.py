import threading
from types import SimpleNamespace

import numpy as np

from oculyx.core.config import VisionConfig
from oculyx.core.types import EventCandidate, EventKind, Frame
from oculyx.reason.transformers_reasoner import TransformersReasoner, whole_sentences
from oculyx.reason.views import ViewConfig


def test_a_full_graphics_card_ends_the_check_but_not_the_program():
    class Full(Exception):
        pass

    def no_memory(*_):
        raise Full

    freed = []
    model = TransformersReasoner.__new__(TransformersReasoner)  # without loading anything
    model.name, model.view, model._busy = "test", ViewConfig(), threading.Lock()
    model._torch = SimpleNamespace(
        cuda=SimpleNamespace(OutOfMemoryError=Full, empty_cache=lambda: freed.append(True))
    )
    model.yes_probability = no_memory
    clip = [Frame("t", i, i / 10, np.zeros((36, 64, 3), np.uint8)) for i in range(4)]
    a = model.assess(EventCandidate("t", EventKind.FALL, 0.0, 0.3, 1.0), clip)
    assert "not enough GPU memory" in a.note and freed and not model._busy.locked()
    assert VisionConfig().judge(a.probability) == "unconfirmed"


def test_a_cut_off_sentence_is_left_out_if_a_whole_one_remains():
    assert whole_sentences(" He sat on a chair and fell. Next to him is a") == "He sat on a chair and fell."
    assert whole_sentences("He fell next to a") == "He fell next to a"
    assert whole_sentences("") == ""
