import sys

import pytest

from oculyx.core import power


def test_works_everywhere():
    assert power.full_speed()
    with power.awake(), power.awake(False):
        pass


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows slows programs down")
def test_windows_is_told_not_to_slow_down_or_sleep():
    import ctypes

    def asked_for() -> tuple[int, int]:
        state = power._Throttling(1, 0, 0)
        kernel = power._kernel
        kernel.GetProcessInformation.argtypes = kernel.SetProcessInformation.argtypes
        assert kernel.GetProcessInformation(kernel.GetCurrentProcess(), 4, state, ctypes.sizeof(state))
        return state.control, state.state

    try:
        assert power.full_speed(False) and asked_for() == (1, 1)
    finally:
        assert power.full_speed() and asked_for() == (1, 0)

    # Setting a state returns the one before.
    keep = 0x80000001
    with power.awake():
        assert power._kernel.SetThreadExecutionState(keep) == keep
    with power.awake(False):
        assert power._kernel.SetThreadExecutionState(0x80000000) == 0x80000000
