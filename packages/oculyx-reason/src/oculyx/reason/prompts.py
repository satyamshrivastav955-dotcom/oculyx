"""Prompts and answer parsing. Kept free of model code so they can be unit-tested and versioned.

`PROMPT_VERSION` goes into every cache key and result record: changing a prompt changes results,
so it must be visible in the numbers.
"""

from __future__ import annotations

import re

from oculyx.core.types import EventKind

PROMPT_VERSION = "fall-confirm-v1"

CONFIRM = {
    EventKind.FALL: (
        "These frames come from a home security camera, in time order. "
        "Did a person fall down accidentally in this clip? "
        "Lying down on purpose on a bed or sofa, sitting down, or bending over is not a fall. "
        "Answer with one word, yes or no."
    ),
}

CLOSE_UP = "The first clip shows the whole room. The second shows the same moments close up."

DESCRIBE = (
    "In one short sentence, describe what the person in these frames is doing. "
    "Do not guess who the person is."
)

_YES = re.compile(r"^\W*(yes|yeah|yep|true)\b", re.IGNORECASE)
_NO = re.compile(r"^\W*(no|nope|false)\b", re.IGNORECASE)


def parse_yes_no(text: str) -> bool | None:
    """True for yes, False for no, None if the model did not answer the question."""
    if _YES.search(text):
        return True
    if _NO.search(text):
        return False
    return None
