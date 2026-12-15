"""Multi-monitor, DPI-aware screen capture with image<->physical coordinate mapping."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

from PIL import Image, ImageGrab

from .dpi import enable_dpi_awareness

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Monitor:
    index: int
    rect: Rect  # physical l, t, r, b
    scale: float
    primary: bool
    work_rect: Rect | None = None

    def __post_init__(self) -> None:
        if self.work_rect is None:
            object.__setattr__(self, "work_rect", self.rect)


@dataclass(frozen=True)
class ScreenMap:
    origin: tuple[int, int]  # physical top-left of captured area
    factor: float  # physical px per image px
    size: tuple[int, int]  # image size

    def to_physical(self, x: float, y: float) -> tuple[int, int]:
        return (
            self.origin[0] + round(x * self.factor),
            self.origin[1] + round(y * self.factor),
        )

    def to_image(self, px: int, py: int) -> tuple[int, int]:
        return (
            round((px - self.origin[0]) / self.factor),
            round((py - self.origin[1]) / self.factor),
        )


@dataclass
class Shot:
    image: Image.Image
    map: ScreenMap


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


_MONITORINFOF_PRIMARY = 1
_MDT_EFFECTIVE_DPI = 0


def list_monitors() -> list[Monitor]:
    enable_dpi_awareness()
    user32 = ctypes.windll.user32
    shcore = ctypes.windll.shcore
    found: list[tuple[Rect, Rect, float, bool]] = []

    proc_t = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )

    def _cb(hmon, _hdc, _rc, _lp):
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(info))
        r = info.rcMonitor
        w = info.rcWork
        dx, dy = ctypes.c_uint(96), ctypes.c_uint(96)
        try:
            if shcore.GetDpiForMonitor(hmon, _MDT_EFFECTIVE_DPI, ctypes.byref(dx), ctypes.byref(dy)) != 0:
                dx.value = 96
        except OSError:
            dx.value = 96
        found.append((
            (r.left, r.top, r.right, r.bottom),
            (w.left, w.top, w.right, w.bottom),
            dx.value / 96.0,
            bool(info.dwFlags & _MONITORINFOF_PRIMARY),
        ))
        return True

    user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.c_void_p, proc_t, wintypes.LPARAM]
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    user32.EnumDisplayMonitors(None, None, proc_t(_cb), 0)
    # Primary first, then by position, for stable indices.
    found.sort(key=lambda m: (not m[3], m[0][1], m[0][0]))
    return [Monitor(i, rect, scale, primary, work) for i, (rect, work, scale, primary) in enumerate(found)]


def virtual_rect(monitors: list[Monitor]) -> Rect:
    return (
        min(m.rect[0] for m in monitors),
        min(m.rect[1] for m in monitors),
        max(m.rect[2] for m in monitors),
        max(m.rect[3] for m in monitors),
    )


def capture(region: Rect | None = None, monitor: int | None = None, max_edge: int = 1568) -> Shot:
    """Grab a physical-pixel region (default: monitor, else whole virtual desktop)."""
    enable_dpi_awareness()
    if region is None:
        monitors = list_monitors()
        if monitor is not None:
            region = monitors[monitor].rect
        else:
            region = virtual_rect(monitors)
    left, top, right, bottom = region
    w, h = right - left, bottom - top
    img = ImageGrab.grab(bbox=region, all_screens=True)
    factor = max(1.0, max(w, h) / max_edge)
    if factor > 1.0:
        size = (min(max_edge, max(1, round(w / factor))), min(max_edge, max(1, round(h / factor))))
        img = img.resize(size, Image.LANCZOS)
    else:
        size = img.size
    return Shot(img, ScreenMap(origin=(left, top), factor=factor, size=size))
