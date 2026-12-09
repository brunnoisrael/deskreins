import time

import pytest
from PIL import ImageGrab

from openagi_desktop.capture import list_monitors, virtual_rect
from openagi_desktop.overlay.border import BorderSet
from openagi_desktop.windows import window_at


def _to_grab_coords(px: int, py: int) -> tuple[int, int]:
    vl, vt, _, _ = virtual_rect(list_monitors())
    return (px - vl, py - vt)


def _inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


@pytest.mark.gui
def test_border_excluded_from_capture(qapp):
    b = BorderSet()
    try:
        b.show()
        b._force_color("#ff00ff")
        qapp.processEvents()
        time.sleep(0.3)
        qapp.processEvents()
        l, t, _r, _b = list_monitors()[0].work_rect
        try:
            img = ImageGrab.grab(all_screens=True).convert("RGB")
        except OSError as e:
            pytest.skip(f"desktop screen grab unavailable (locked/headless?): {e}")
        px = img.getpixel(_to_grab_coords(l + 2, t + 50))
        assert px != (255, 0, 255)
    finally:
        b.close()


@pytest.mark.gui
def test_border_does_not_cover_taskbar_or_take_clicks(qapp):
    b = BorderSet()
    try:
        b.show()
        qapp.processEvents()
        m = list_monitors()[0]
        # Every edge window for monitor 0 must lie inside monitor 0's work_rect
        for w in b.windows[:4]:
            assert _inside(w.geometry_physical(), m.work_rect)
        under = window_at(m.work_rect[0] + 2, m.work_rect[1] + 50)
        assert under is None or under.exe != "python.exe"
    finally:
        b.close()
