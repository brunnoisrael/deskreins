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
