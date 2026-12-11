from openagi_desktop.config import Config
from openagi_desktop.safety import policy as policy_mod
from openagi_desktop.safety.policy import AppPolicy, Tier
from openagi_desktop.windows import WindowInfo


def W(exe, elevated=False, hwnd=0):
    return WindowInfo(hwnd, "t", exe, 2, (0, 0, 1, 1), elevated, 0)


def test_every_app_is_full_by_default():
    p = AppPolicy(Config())
    for exe in ("notepad.exe", "msedge.exe", "chrome.exe", "windowsterminal.exe", "code.exe",
                "paint.exe", "bitwarden.exe", ""):
        assert p.tier(exe) is Tier.FULL


def test_no_input_type_is_restricted_in_any_app():
    p = AppPolicy(Config())
    for exe in ("msedge.exe", "windowsterminal.exe", "powershell.exe", "code.exe", "mspaint.exe"):
        for action in ("click", "click_alt", "drag", "scroll", "type", "focus", "launch"):
            assert p.check(action, W(exe)).ok, (exe, action)
        assert p.check("key", W(exe), [0x5B, 0x52]).ok  # win+r


def test_owner_denied_apps_are_refused():
    p = AppPolicy(Config(denied_apps={"Evil.exe"}))
    assert p.tier("C:/x/EVIL.EXE") is Tier.DENIED
    assert p.check("click", W("evil.exe")).reason == "denied"


def test_elevated_window_needs_elevated_server(monkeypatch):
    monkeypatch.setattr(policy_mod, "self_is_elevated", lambda: False)
    p = AppPolicy(Config())
    assert p.check("click", W("regedit.exe", True)).reason == "elevated"
    monkeypatch.setattr(policy_mod, "self_is_elevated", lambda: True)
    assert p.check("click", W("regedit.exe", True)).ok


def test_no_window_and_bad_input():
    p = AppPolicy(Config())
    assert p.check("click", None).ok and p.check("scroll", None).ok and p.check("drag", None).ok
    for a in ("type", "key", "focus", "launch"):
        assert p.check(a, None, [0x41]).reason == "no_window"
    assert p.check("explode", W("notepad.exe")).reason == "unknown_action"
    assert p.check("key", W("notepad.exe"), []).reason == "bad_keys"
