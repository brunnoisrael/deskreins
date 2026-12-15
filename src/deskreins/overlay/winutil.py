"""Win32 + Qt helpers for topmost, non-activating, click-through, capture-excluded overlays."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from ..dpi import enable_dpi_awareness

_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_LAYERED = 0x00080000
_WS_EX_NOACTIVATE = 0x08000000
_WDA_EXCLUDEFROMCAPTURE = 0x11

_HWND_TOPMOST = wintypes.HWND(-1)
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020


def _user32():
    u = ctypes.windll.user32
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = wintypes.LONG
    u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    u.SetWindowLongW.restype = wintypes.LONG
    u.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    u.SetWindowDisplayAffinity.restype = wintypes.BOOL
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.SetWindowPos.restype = wintypes.BOOL
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.GetWindowRect.restype = wintypes.BOOL
    return u


def make_overlay_window(w: QWidget, clickable: bool = False) -> bool:
    """Configure Qt flags and Win32 extended styles + WDA_EXCLUDEFROMCAPTURE.
    Returns True if SetWindowDisplayAffinity succeeded."""
    enable_dpi_awareness()
    flags = (
        Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.WindowStaysOnTopHint
        | Qt.WindowType.Tool
        | Qt.WindowType.WindowDoesNotAcceptFocus
    )
    if not clickable:
        flags |= Qt.WindowType.WindowTransparentForInput
    w.setWindowFlags(flags)
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    hwnd = int(w.winId())
    if sys.platform != "win32":
        return False
    u = _user32()
    ex = u.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    ex |= _WS_EX_NOACTIVATE | _WS_EX_TOOLWINDOW
    if clickable:
        ex &= ~_WS_EX_TRANSPARENT
    else:
        ex |= _WS_EX_LAYERED | _WS_EX_TRANSPARENT
    u.SetWindowLongW(hwnd, _GWL_EXSTYLE, ex)
    return bool(u.SetWindowDisplayAffinity(hwnd, _WDA_EXCLUDEFROMCAPTURE))


def set_clickable(w: QWidget, clickable: bool) -> None:
    """Toggle click-through at runtime without activating the window."""
    was_visible = w.isVisible()
    w.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not clickable)
    if sys.platform == "win32":
        hwnd = int(w.winId())
        u = _user32()
        ex = u.GetWindowLongW(hwnd, _GWL_EXSTYLE)
        if clickable:
            ex &= ~_WS_EX_TRANSPARENT
        else:
            ex |= _WS_EX_LAYERED | _WS_EX_TRANSPARENT
        u.SetWindowLongW(hwnd, _GWL_EXSTYLE, ex)
    if was_visible:
        w.show()


def set_physical_geometry(w: QWidget, left: int, top: int, right: int, bottom: int) -> None:
    """Position and size a window in physical screen pixels without activating it."""
    pw = max(1, right - left)
    ph = max(1, bottom - top)
    dpr = w.devicePixelRatioF() or 1.0
    w.setGeometry(round(left / dpr), round(top / dpr), max(1, round(pw / dpr)), max(1, round(ph / dpr)))
    if sys.platform != "win32":
        return
    hwnd = int(w.winId())
    _user32().SetWindowPos(
        hwnd, _HWND_TOPMOST, left, top, pw, ph,
        _SWP_NOZORDER | _SWP_NOACTIVATE,
    )


def geometry_physical(w: QWidget) -> tuple[int, int, int, int]:
    """Return the window's physical screen rect (l, t, r, b)."""
    if sys.platform != "win32":
        g = w.geometry()
        return (g.x(), g.y(), g.x() + g.width(), g.y() + g.height())
    rect = wintypes.RECT()
    _user32().GetWindowRect(int(w.winId()), ctypes.byref(rect))
    return (rect.left, rect.top, rect.right, rect.bottom)
