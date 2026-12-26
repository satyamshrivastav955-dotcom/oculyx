"""What tells a possible fall from ordinary life, cheaply enough for every picture."""

from __future__ import annotations

from oculyx.core.interfaces import EventRule
from oculyx.perceive.rules.fall import FallRule
from oculyx.perceive.rules.posture import PostureRule


def fall_rules() -> list[EventRule]:
    """The rules of the product. Each may report a possible fall, and none can silence another. The second
    has nothing to say when the detector does not find the points of the body."""
    return [FallRule(), PostureRule()]
