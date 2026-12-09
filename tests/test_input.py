"""All tests monkeypatch `_send`; nothing here injects real input."""
import openagi_desktop.input as input_mod
from openagi_desktop.input import release_all, unicode_events
from openagi_desktop.keys import VK_SHIFT

VR = (-1920, 0, 2560, 1440)


def test_unicode_events_surrogates():
    ev = unicode_events("ç😀")
    assert len(ev) == 2 * (1 + 2)
    assert [e.ki.wScan for e in ev[2:]] == [0xD83D, 0xD83D, 0xDE00, 0xDE00]


def test_newline_is_return():
    ev = unicode_events("\n")
    assert [e.ki.wVk for e in ev] == [0x0D, 0x0D]


def test_release_all_after_down(monkeypatch):
    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    input_mod._down_key(VK_SHIFT)
    release_all()
    assert input_mod._pressed == set() and any(input_mod._is_keyup(e, VK_SHIFT) for e in sent)


def test_release_all_buttons(monkeypatch):
    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    input_mod._button_down("left")
    release_all()
    assert input_mod._pressed == set()
    assert any(e.mi.dwFlags & input_mod.MOUSEEVENTF_LEFTUP for e in sent)


def test_absolute_normalization_virtual_desktop():
    assert input_mod._normalize(-1920, 0, vrect=VR) == (0, 0)
    assert input_mod._normalize(2559, 1439, vrect=VR) == (65535, 65535)


def test_click_sends_virtualdesk_absolute(monkeypatch):
    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    monkeypatch.setattr(input_mod, "_normalize", lambda x, y, vrect=None: (1, 2))
    monkeypatch.setattr(input_mod.time, "sleep", lambda s: None)
    input_mod.click(10, 20)
    assert sent[0].mi.dwFlags & input_mod.MOUSEEVENTF_VIRTUALDESK
    assert sent[0].mi.dwFlags & input_mod.MOUSEEVENTF_ABSOLUTE
    assert input_mod._pressed == set()


def test_press_releases_even_on_error(monkeypatch):
    """Down of 'A' fails; ctrl is released; the key-up send failing too must not stop others."""
    sent = []

    def fake(evs):
        if any(e.ki.wVk == 0x41 for e in evs if e.type == input_mod.INPUT_KEYBOARD) and not any(
            e.ki.dwFlags & input_mod.KEYEVENTF_KEYUP for e in evs
        ):
            raise OSError("down A failed")
        if any(input_mod._is_keyup(e, 0x10) for e in evs):
            raise OSError("up shift failed")
        sent.extend(evs)

    monkeypatch.setattr(input_mod, "_send", fake)
    import pytest

    with pytest.raises(OSError, match="down A failed"):
        input_mod.press([0x11, 0x10, 0x41])
    # A never went down -> no key-up for A; ctrl still released despite shift up failing.
    assert not any(input_mod._is_keyup(e, 0x41) for e in sent)
    assert any(input_mod._is_keyup(e, 0x11) for e in sent)
    input_mod._pressed.clear()


def test_press_refuses_forbidden(monkeypatch):
    import pytest

    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    for combo in ([0x5B, 0x52], [0x11, 0x1B], [0x5C]):
        with pytest.raises(ValueError):
            input_mod.press(combo)
    assert sent == [] and input_mod._pressed == set()


def test_release_all_send_failure_keeps_state(monkeypatch):
    import pytest

    input_mod._pressed.clear()
    monkeypatch.setattr(input_mod, "_send", lambda evs: None)
    input_mod._down_key(VK_SHIFT)

    def boom(evs):
        raise OSError("nope")

    monkeypatch.setattr(input_mod, "_send", boom)
    with pytest.raises(OSError):
        release_all()
    assert VK_SHIFT in input_mod._pressed  # still tracked for retry
    input_mod._atexit_release()  # must never raise
    monkeypatch.setattr(input_mod, "_send", lambda evs: None)
    release_all()
    assert input_mod._pressed == set()


def test_pressed_guarded_by_rlock():
    assert hasattr(input_mod, "_lock")
    with input_mod._lock:
        with input_mod._lock:  # reentrant
            pass


def test_release_stale(monkeypatch):
    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    down = {0x10, 0x01}  # shift and left button physically/logically down
    monkeypatch.setattr(input_mod, "_async_down", lambda vk: vk in down)
    released = input_mod.release_stale()
    assert sorted(released) == [0x01, 0x10]
    assert any(input_mod._is_keyup(e, 0x10) for e in sent)
    assert any(e.type == input_mod.INPUT_MOUSE and e.mi.dwFlags & input_mod.MOUSEEVENTF_LEFTUP for e in sent)
    sent.clear()
    down.clear()
    assert input_mod.release_stale() == [] and sent == []


def test_drag_should_abort_releases_button(monkeypatch):
    sent = []
    monkeypatch.setattr(input_mod, "_send", lambda evs: sent.extend(evs))
    monkeypatch.setattr(input_mod, "_normalize", lambda x, y, vrect=None: (x, y))
    monkeypatch.setattr(input_mod.time, "sleep", lambda s: None)
    checks = []

    def abort():
        checks.append(1)
        return len(checks) >= 3

    assert input_mod.drag((0, 0), (120, 0), steps=12, should_abort=abort) is False
    assert input_mod._pressed == set()
    assert any(e.type == input_mod.INPUT_MOUSE and e.mi.dwFlags & input_mod.MOUSEEVENTF_LEFTUP for e in sent)
    moves = [e for e in sent if e.type == input_mod.INPUT_MOUSE and e.mi.dwFlags & input_mod.MOUSEEVENTF_MOVE]
    assert len(moves) < 13  # stopped early
    sent.clear()
    assert input_mod.drag((0, 0), (120, 0), steps=4) is True
