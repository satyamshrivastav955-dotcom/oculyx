"""Settings for all tests."""

from oculyx.core.power import full_speed

# Windows slows down programs without a window, and some tests have a time limit.
full_speed()
