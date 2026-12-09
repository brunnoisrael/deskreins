from pathlib import Path

from openagi_desktop.config import Config, load_config
from openagi_desktop.safety import policy as policy_mod
from openagi_desktop.safety.policy import AppPolicy, Tier
from openagi_desktop.windows import WindowInfo


def W(exe, elevated=False, hwnd=0):
    return WindowInfo(hwnd, "t", exe, 2, (0, 0, 1, 1), elevated, 0)


def test_tiers(tmp_path):
    p = AppPolicy(Config(allowed_apps={"notepad.exe"}, denied_apps={"evil.exe"}), tmp_path / "c.toml")
    assert p.tier("notepad.exe") is Tier.FULL and p.tier("evil.exe") is Tier.DENIED
    assert p.tier("bitwarden.exe") is Tier.DENIED and p.tier("windowsterminal.exe") is Tier.CLICK_ONLY
    assert p.tier("paint.exe") is Tier.UNKNOWN
    assert p.tier("C:/Apps/NotePad.EXE") is Tier.FULL


def test_click_only_blocks_typing(tmp_path):
    p = AppPolicy(Config(set(), set()), tmp_path / "c.toml")
    w = W("windowsterminal.exe")
    assert p.check("type", w).reason == "click_only"
    assert p.check("drag", w).reason == "click_only"
    assert p.check("click", w).ok


def test_elevated_window_blocked(monkeypatch, tmp_path):
    monkeypatch.setattr(policy_mod, "self_is_elevated", lambda: False)
    p = AppPolicy(Config({"regedit.exe"}, set()), tmp_path / "c.toml")
    assert p.check("click", W("regedit.exe", True)).reason == "elevated"
    monkeypatch.setattr(policy_mod, "self_is_elevated", lambda: True)
    assert p.check("click", W("regedit.exe", True)).ok


def test_desktop_denied_unknown_and_keys(tmp_path):
    p = AppPolicy(Config({"notepad.exe"}, set()), tmp_path / "c.toml")
    assert p.check("click", None).ok and p.check("scroll", None).ok
    assert p.check("click", W("keepass.exe")).reason == "denied"
    assert p.check("click", W("paint.exe")).reason == "needs_approval"
    assert p.check("key", W("notepad.exe"), [0x5B]).reason == "forbidden_keys"
    assert p.check("key", W("notepad.exe"), [0x41]).ok


def test_credential_dialog_class_denied(monkeypatch, tmp_path):
    monkeypatch.setattr(policy_mod, "_window_class", lambda hwnd: "Credential Dialog Xaml Host")
    p = AppPolicy(Config({"explorer.exe"}, set()), tmp_path / "c.toml")
    assert p.check("click", W("explorer.exe", hwnd=5)).reason == "denied"


def test_allow_always_persists_and_deny(tmp_path):
    path = tmp_path / "c.toml"
    p = AppPolicy(Config(set(), set()), path)
    p.allow_once("a.exe")
    assert p.tier("a.exe") is Tier.FULL and not path.exists()
    p.allow_always("b.exe")
    assert load_config(path).allowed_apps == {"b.exe"}
    p.deny("a.exe")
    assert p.tier("a.exe") is Tier.DENIED


def test_unknown_action_refused(tmp_path):
    p = AppPolicy(Config({"notepad.exe"}, set()), tmp_path / "c.toml")
    assert p.check("explode", W("notepad.exe")).reason == "unknown_action"
    assert p.check("explode", None).reason == "unknown_action"


def test_no_window_only_click_scroll(tmp_path):
    p = AppPolicy(Config(set(), set()), tmp_path / "c.toml")
    for a in ("type", "key", "drag", "focus", "launch"):
        assert p.check(a, None, [0x41]).reason == "no_window"


def test_empty_exe_not_a_grant(tmp_path):
    import pytest
    path = tmp_path / "c.toml"
    p = AppPolicy(Config(set(), set()), path)
    assert p.tier("") is Tier.DENIED and p.tier("C:/") is Tier.DENIED
    for fn in (p.allow_once, p.allow_always, p.deny):
        with pytest.raises(ValueError):
            fn("")
    assert not path.exists()


def test_class_lookup_failure_denied(monkeypatch, tmp_path):
    p = AppPolicy(Config({"explorer.exe"}, set()), tmp_path / "c.toml")
    monkeypatch.setattr(policy_mod, "_window_class", lambda hwnd: None if hwnd else "")
    assert p.check("click", W("explorer.exe", hwnd=5)).reason == "denied"
    assert p.check("click", W("explorer.exe", hwnd=0)).ok


def test_win32_class_failure_returns_none(monkeypatch):
    assert policy_mod._window_class(0) == ""
    assert policy_mod._window_class(0x7FFFFFF1) is None  # invalid hwnd


def test_key_requires_vks(tmp_path):
    p = AppPolicy(Config({"notepad.exe"}, set()), tmp_path / "c.toml")
    assert p.check("key", W("notepad.exe")).reason == "forbidden_keys"
    assert p.check("key", W("notepad.exe"), []).reason == "forbidden_keys"


def test_click_alt_blocked_in_click_only_and_without_window(tmp_path, monkeypatch):
    monkeypatch.setattr(policy_mod, "_window_class", lambda hwnd: "")
    p = AppPolicy(Config({"notepad.exe"}, set()), tmp_path / "c.toml")
    assert p.check("click_alt", W("windowsterminal.exe")).reason == "click_only"
    assert p.check("click_alt", None).reason == "no_window"
    assert p.check("click_alt", W("notepad.exe")).ok
