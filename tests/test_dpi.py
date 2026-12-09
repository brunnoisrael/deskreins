import sys

import pytest

from openagi_desktop.dpi import enable_dpi_awareness, is_per_monitor_v2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_enable_dpi_awareness_sets_per_monitor_v2():
    import ctypes

    enable_dpi_awareness()
    enable_dpi_awareness()  # idempotent
    user32 = ctypes.windll.user32
    user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cur = user32.GetThreadDpiAwarenessContext()
    assert user32.AreDpiAwarenessContextsEqual(cur, ctypes.c_void_p(-4))
    assert is_per_monitor_v2()
