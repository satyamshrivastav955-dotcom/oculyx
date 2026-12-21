from oculyx.core.types import EventKind
from oculyx.reason.prompts import CONFIRM


def test_every_kind_of_event_can_be_asked_about():
    assert set(CONFIRM) == set(EventKind)
