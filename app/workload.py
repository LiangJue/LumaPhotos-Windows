"""Cooperation between foreground previews and explicit, low-priority analysis."""

import ctypes
import os
import time

QUIET_INTERVAL = 0.35
_last_request = 0.0


def foreground_read():
    global _last_request
    _last_request = time.monotonic()


def foreground_busy():
    return time.monotonic() - _last_request < QUIET_INTERVAL


def yield_to_viewer(cancel):
    # Give a scrub/scroll burst first use of the disk. Still advance slowly
    # if the user keeps browsing. Cancellation wakes the worker immediately.
    end = time.monotonic() + 0.75
    while time.monotonic() < end and time.monotonic() - _last_request < QUIET_INTERVAL:
        if cancel.wait(0.06):
            return


def lower_priority():
    if os.name == "nt":
        # Only the short-lived analysis thread, never the app or user's machine.
        api = ctypes.windll.kernel32
        api.SetThreadPriority(ctypes.c_void_p(-2), -1)


def memory_pressure():
    if os.name != "nt":
        return False
    # MEMORYSTATUSEX starts with two DWORDs followed by seven DWORDLONGs.
    stats = (ctypes.c_uint64 * 8)()
    ctypes.cast(stats, ctypes.POINTER(ctypes.c_uint32))[0] = ctypes.sizeof(stats)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)):
        return False
    total, available = stats[1], stats[2]
    return available < min(2 * 1024**3, max(1024**3, total // 16))
