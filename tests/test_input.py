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
    calls = []

    def fake(evs):
        calls.append(evs)
        if len(calls) == 2:
            raise OSError("boom")

    monkeypatch.setattr(input_mod, "_send", fake)
    try:
        input_mod.press([0x11, 0x41])
    except OSError:
        pass
    assert input_mod._pressed == set()
    input_mod._pressed.clear()
