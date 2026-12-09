"""Process DPI awareness (per-monitor v2)."""
from __future__ import annotations

import ctypes
import logging
import sys

log = logging.getLogger(__name__)

_PER_MONITOR_AWARE_V2 = -4
_done = False


def is_per_monitor_v2() -> bool:
    """True if the current thread's DPI awareness context is PER_MONITOR_AWARE_V2."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    try:
        user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.AreDpiAwarenessContextsEqual.restype = ctypes.c_int
        cur = user32.GetThreadDpiAwarenessContext()
        return bool(user32.AreDpiAwarenessContextsEqual(cur, ctypes.c_void_p(_PER_MONITOR_AWARE_V2)))
    except (AttributeError, OSError):
        return False


def enable_dpi_awareness() -> None:
    """Make the process PER_MONITOR_AWARE_V2. Idempotent; never raises; no-op off Windows."""
    global _done
    if _done or sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
        ok = bool(user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_AWARE_V2)))
    except (AttributeError, OSError):
        ok = False
    if not ok:
        # Fails (returns FALSE) if awareness was already set elsewhere, or on old Windows.
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
    if is_per_monitor_v2():
        _done = True
    else:
        log.warning("could not enable PER_MONITOR_AWARE_V2 DPI awareness; coordinates may be wrong on scaled displays")
