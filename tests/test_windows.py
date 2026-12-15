import dataclasses
import os
import subprocess
import time

import pytest

from deskreins.dpi import enable_dpi_awareness
from deskreins.windows import (
    WindowInfo,
    focus,
    foreground,
    is_elevated,
    launch,
    list_windows,
    self_is_elevated,
    window_at,
)

enable_dpi_awareness()


def test_windowinfo_frozen():
    w = WindowInfo(1, "t", "a.exe", 2, (0, 0, 1, 1), False, 0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        w.title = "x"


def test_self_elevation_is_bool():
    assert isinstance(self_is_elevated(), bool)
    assert isinstance(is_elevated(os.getpid()), bool)


def test_integrity_level_for_current_process():
    from deskreins.windows import integrity_level, self_integrity_level
    il = integrity_level(os.getpid())
    assert il is not None and il >= 0x1000
    assert self_integrity_level() == il


def test_resolve_uwp_pid_returns_child_pid(monkeypatch):
    from deskreins import windows as wmod
    monkeypatch.setattr(wmod, "_pid", lambda hwnd: 100 if hwnd == 1 else 200)
    monkeypatch.setattr(wmod.user32, "EnumChildWindows",
                        lambda hwnd, cb, lp: (cb(2, lp), True)[1])
    assert wmod._resolve_uwp_pid(1, 100) == 200


@pytest.mark.gui
def test_launch_and_find_notepad():
    before = {w.hwnd for w in list_windows() if w.exe == "notepad.exe"}
    pid = launch("notepad.exe")
    assert isinstance(pid, int)
    mine = []
    try:
        deadline = time.time() + 8
        while time.time() < deadline and not mine:
            time.sleep(0.5)
            mine = [w for w in list_windows()
                    if w.exe == "notepad.exe" and (w.pid == pid or w.hwnd not in before)]
        assert mine, "notepad window not found"
        w = mine[0]
        assert w.exe == "notepad.exe" and w.monitor >= 0 and w.rect[2] > w.rect[0]
        assert focus(w.hwnd)
        time.sleep(0.3)
        assert foreground().hwnd == w.hwnd
    finally:
        pids = {w.pid for w in list_windows() if w.exe == "notepad.exe" and w.hwnd not in before}
        pids.add(pid)
        for p in pids:
            subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)


@pytest.mark.gui
def test_window_at_center_of_foreground():
    fg = foreground()
    assert fg is not None
    l, t, r, b = fg.rect
    assert window_at((l + r) // 2, (t + b) // 2).hwnd == fg.hwnd


def test_list_windows_enables_dpi_awareness_itself():
    import subprocess
    import sys
    code = (
        "from deskreins.windows import list_windows\n"
        "from deskreins.dpi import is_per_monitor_v2\n"
        "assert not is_per_monitor_v2()\n"
        "list_windows()\n"
        "assert is_per_monitor_v2()\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": "src"})
    assert r.returncode == 0, r.stderr
