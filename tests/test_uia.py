import subprocess
import time

import pytest

from openagi_desktop.capture import ScreenMap
from openagi_desktop.uia import Element, snapshot, summarize
from openagi_desktop.windows import WindowInfo, launch, list_windows


def test_summarize_uses_image_coords():
    m = ScreenMap(origin=(0, 0), factor=2.0, size=(800, 600))
    e = Element(1, "Save", "Button", (100, 100, 140, 120), frozenset({"invoke"}), False, True, 1)
    out = summarize([e], WindowInfo(1, "Doc", "notepad.exe", 2, (0, 0, 800, 600), False, 0), m)
    assert '[1] Button "Save" @(60,55) {invoke}' in out
    assert out.splitlines()[0] == 'window: "Doc" (notepad.exe)'


@pytest.mark.gui
def test_snapshot_notepad_has_edit_and_password_flag_false():
    before = {w.hwnd for w in list_windows() if w.exe == "notepad.exe"}
    pid = launch("notepad.exe")
    try:
        mine = []
        deadline = time.time() + 8
        while time.time() < deadline and not mine:
            time.sleep(0.5)
            mine = [w for w in list_windows()
                    if w.exe == "notepad.exe" and (w.pid == pid or w.hwnd not in before)]
        assert mine, "notepad window not found"
        time.sleep(1.0)
        els = snapshot(mine[0])
        assert any(e.role in {"Edit", "Document"} for e in els), [e.role for e in els]
        assert not any(e.is_password for e in els)
        assert [e.id for e in els] == list(range(1, len(els) + 1))
        keys = [(e.rect[1], e.rect[0]) for e in els]
        assert keys == sorted(keys)
    finally:
        pids = {w.pid for w in list_windows() if w.exe == "notepad.exe" and w.hwnd not in before}
        pids.add(pid)
        for p in pids:
            subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True)


def test_snapshot_returns_partial_on_timeout(monkeypatch):
    from openagi_desktop import uia

    def slow(window, max_elements, out, stop):
        out.append(("B", "Button", (0, 50, 10, 60), frozenset(), False, True, 1))
        out.append(("A", "Button", (0, 10, 10, 20), frozenset(), False, True, 1))
        time.sleep(5)

    monkeypatch.setattr(uia, "_walk", slow)
    t0 = time.time()
    els = snapshot(WindowInfo(1, "t", "a.exe", 2, (0, 0, 1, 1), False, 0), timeout_s=0.3)
    assert time.time() - t0 < 2
    assert [(e.id, e.name) for e in els] == [(1, "A"), (2, "B")]
