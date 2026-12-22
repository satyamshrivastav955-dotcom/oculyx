"""Prompts, kept free of model code.

`PROMPT_VERSION` names the question that decides whether it was a fall. It goes into every cache key and
result record, because another question gives other results. The other prompts come after that answer and
cannot change it.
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

# Without the second sentence, the model finds every second person when asked for a name such as "anna".
# Descriptions never say who somebody is, and an answer must not look as if they did.
MATCH = (
    'A home camera saved a moment described as: "{text}" Does this moment match the search "{question}"? '
    "If the description does not say so, the answer is no. Answer with one word, yes or no."
)

# "First" and "next" matter: asked only what the person is doing, the model leaves out one fall in five,
# and what the description leaves out cannot be found (experiments/search.py).
DESCRIBE = (
    "In one sentence, say what the person was doing first and what happened next, and name the furniture "
    "and objects involved. Do not guess who the person is."
)
