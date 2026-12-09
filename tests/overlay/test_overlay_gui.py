import ctypes
from ctypes import wintypes
import subprocess
import sys
import time

import pytest
from PIL import ImageGrab

from openagi_desktop.capture import list_monitors, virtual_rect
from openagi_desktop.config import Config
from openagi_desktop.overlay.bubble import Bubble
from openagi_desktop.overlay.ghost import Ghost
from openagi_desktop.overlay.state import OverlayModel
from openagi_desktop.overlay.winutil import set_physical_geometry


def _has_visible_window_for_pid(pid: int) -> bool:
    u = ctypes.windll.user32
    found = False
    proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lp):
        nonlocal found
        if u.IsWindowVisible(hwnd):
            wpid = wintypes.DWORD(0)
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value == pid:
                found = True
                return False
        return True

    u.EnumWindows(proc_t(_cb), 0)
    return found


def _to_grab_coords(px: int, py: int) -> tuple[int, int]:
    vl, vt, _, _ = virtual_rect(list_monitors())
    return (px - vl, py - vt)


@pytest.mark.gui
def test_overlay_dies_with_process():
    p = subprocess.Popen(
        [sys.executable, "-c",
         "import os; print(os.getpid(), flush=True); "
         "from tests.overlay.helpers import run_overlay_demo; run_overlay_demo()"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        child_pid = int(p.stdout.readline().strip())
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and not _has_visible_window_for_pid(child_pid):
            time.sleep(0.1)
        assert _has_visible_window_for_pid(child_pid)
        p.kill()
        p.wait(timeout=5)
        # Parent watchdog polls every 1 s; wait up to 2.5 s for overlay process to exit.
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and _has_visible_window_for_pid(child_pid):
            time.sleep(0.1)
        assert not _has_visible_window_for_pid(child_pid)
    finally:
        if p.poll() is None:
            p.kill()


@pytest.mark.gui
def test_bubble_and_ghost_excluded_from_capture(qapp):
    b = Bubble(Config(), lambda: None, lambda _r, _c: None)
    g = Ghost()
    try:
        m = OverlayModel(client="test", state="acting", why="checking exclusion", last_activity=time.monotonic())
        b.update_state(m, now=time.monotonic())
        b._force_color("#ff00ff")
        g.move_to(200, 200)
        g._force_color("#ff00ff")
        set_physical_geometry(b, 80, 80, 280, 200)
        qapp.processEvents()
        time.sleep(0.3)
        qapp.processEvents()
        assert b.affinity_ok is True and b.controls.affinity_ok is True and g.affinity_ok is True
        try:
            img = ImageGrab.grab(all_screens=True).convert("RGB")
        except OSError as e:
            pytest.skip(f"desktop screen grab unavailable (locked/headless?): {e}")
        assert img.getpixel(_to_grab_coords(150, 140)) != (255, 0, 255)
        assert img.getpixel(_to_grab_coords(200, 200)) != (255, 0, 255)
    finally:
        b.close()
        g.close()
