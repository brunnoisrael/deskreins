"""Process DPI awareness (per-monitor v2)."""
from __future__ import annotations

import ctypes
import sys

_PER_MONITOR_AWARE_V2 = -4
_done = False


def enable_dpi_awareness() -> None:
    """Make the process PER_MONITOR_AWARE_V2. Idempotent; no-op off Windows."""
    global _done
    if _done or sys.platform != "win32":
        return
    _done = True
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_AWARE_V2))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass
