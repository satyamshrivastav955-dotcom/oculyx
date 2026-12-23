"""Keeps Windows from slowing Oculyx down, or sending the computer to sleep, while it watches.

Windows 11 runs programs without a visible window on the slowest cores to save energy, and an idle computer
goes to sleep. Both are right for most programs and wrong for a monitor, which matters most when nobody is
looking at it. Other systems do neither to a program that was started on purpose, so nothing is done there.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _POWER_THROTTLING, _EXECUTION_SPEED = 4, 1
    _CONTINUOUS, _SYSTEM_REQUIRED = 0x80000000, 1

    class _Throttling(ctypes.Structure):
        _fields_ = [("version", wintypes.ULONG), ("control", wintypes.ULONG), ("state", wintypes.ULONG)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel.SetProcessInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.POINTER(_Throttling), wintypes.DWORD
    ]  # fmt: skip
    _kernel.SetThreadExecutionState.argtypes = [wintypes.DWORD]
    _kernel.SetThreadExecutionState.restype = wintypes.DWORD

    def full_speed(on: bool = True) -> bool:
        """Never slow this program down, or, for a comparison, always do. Returns whether that worked."""
        wish = _Throttling(1, _EXECUTION_SPEED, 0 if on else _EXECUTION_SPEED)
        size = ctypes.sizeof(wish)
        done = _kernel.SetProcessInformation(_kernel.GetCurrentProcess(), _POWER_THROTTLING, wish, size)
        if not done:
            log.warning("Windows may slow Oculyx down (error %s)", ctypes.get_last_error())
        return bool(done)

    @contextmanager
    def awake(wanted: bool = True) -> Iterator[None]:
        """The computer does not fall asleep by itself. Closing the lid still sends it to sleep."""
        if wanted and not _kernel.SetThreadExecutionState(_CONTINUOUS | _SYSTEM_REQUIRED):
            log.warning("the computer may fall asleep while it watches")
        try:
            yield
        finally:
            if wanted:
                _kernel.SetThreadExecutionState(_CONTINUOUS)

else:

    def full_speed(on: bool = True) -> bool:
        return True

    @contextmanager
    def awake(wanted: bool = True) -> Iterator[None]:
        yield
