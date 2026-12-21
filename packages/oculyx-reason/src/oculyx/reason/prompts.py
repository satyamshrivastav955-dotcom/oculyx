"""Prompts, kept free of model code.

`PROMPT_VERSION` goes into every cache key and result record: changing a prompt changes results,
so it must be visible in the numbers.
"""

from __future__ import annotations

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
