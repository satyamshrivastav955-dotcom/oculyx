from oculyx.core.types import EventKind
from oculyx.reason.prompts import CONFIRM, MATCH


def test_every_kind_of_event_can_be_asked_about():
    assert set(CONFIRM) == set(EventKind)


def test_a_question_or_description_with_braces_is_only_text():
    asked = MATCH.format(text="A {person} falls.", question="{question} {0}")
    assert "A {person} falls." in asked and '"{question} {0}"' in asked
