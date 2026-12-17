import pytest

from oculyx.core.types import EventKind
from oculyx.reason.prompts import CONFIRM, PROMPT_VERSION, parse_yes_no


@pytest.mark.parametrize("text", ["yes", "Yes.", " YES, the person fell", "yeah", "**Yes**"])
def test_yes(text):
    assert parse_yes_no(text) is True


@pytest.mark.parametrize("text", ["no", "No.", "NO - they lay down", "nope"])
def test_no(text):
    assert parse_yes_no(text) is False


@pytest.mark.parametrize("text", ["", "The person is", "maybe", "not sure", "noted yes"])
def test_unparseable_is_none(text):
    assert parse_yes_no(text) is None


def test_every_confirmable_kind_has_a_prompt_and_version():
    assert EventKind.FALL in CONFIRM
    assert PROMPT_VERSION
