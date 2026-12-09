"""Per-app permission tiers and action checks."""
from __future__ import annotations

import ctypes
import ntpath
import threading
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from ..config import Config, save_config
from ..keys import is_forbidden
from ..windows import WindowInfo, self_is_elevated


class Tier(Enum):
    DENIED = "denied"
    CLICK_ONLY = "click_only"
    FULL = "full"
    UNKNOWN = "unknown"


ALWAYS_DENIED = {
    "1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe",
    "credentialuibroker.exe", "consent.exe", "securityhealthsystray.exe",
    "windowsdefender.exe",
}
CLICK_ONLY_APPS = {
    "windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe",
    "code.exe", "cursor.exe", "idea64.exe", "pycharm64.exe", "opencode.exe",
    "opencode-cli.exe", "wezterm-gui.exe", "alacritty.exe",
}
DENIED_WINDOW_CLASSES = {"credential dialog xaml host"}
# click_alt = right/middle click: context menus can paste into terminals.
_CLICK_ONLY_BLOCKED = {"type", "key", "drag", "click_alt"}
KNOWN_ACTIONS = {"click", "click_alt", "drag", "scroll", "type", "key", "focus", "launch"}


@dataclass
class Decision:
    ok: bool
    reason: str = ""


def _norm(exe: str) -> str:
    return ntpath.basename((exe or "").replace("/", "\\")).lower()


def _window_class(hwnd: int) -> str | None:
    """Class name, "" when there is no hwnd, None when the lookup fails."""
    if not hwnd:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(256)
        n = ctypes.windll.user32.GetClassNameW(hwnd, buf, 256)
        return buf.value if n else None
    except Exception:
        return None


def _require(exe: str) -> str:
    e = _norm(exe)
    if not e:
        raise ValueError("empty app name")
    return e


class AppPolicy:
    def __init__(self, cfg: Config, config_path: Path | None = None) -> None:
        self._cfg = cfg
        self._path = config_path
        self._once: set[str] = set()
        self._session_denied: set[str] = set()
        self._lock = threading.Lock()

    def tier(self, exe: str) -> Tier:
        e = _norm(exe)
        if not e:
            return Tier.DENIED
        with self._lock:
            if e in ALWAYS_DENIED or e in self._cfg.denied_apps or e in self._session_denied:
                return Tier.DENIED
            if e in CLICK_ONLY_APPS:
                return Tier.CLICK_ONLY
            if e in self._cfg.allowed_apps or e in self._once:
                return Tier.FULL
        return Tier.UNKNOWN

    def allow_once(self, exe: str) -> None:
        with self._lock:
            self._once.add(_require(exe))

    def allow_always(self, exe: str) -> None:
        e = _require(exe)
        with self._lock:
            self._cfg.allowed_apps.add(e)
            self._cfg.denied_apps.discard(e)
            self._session_denied.discard(e)
            save_config(self._cfg, self._path)

    def deny(self, exe: str) -> None:
        e = _require(exe)
        with self._lock:
            self._once.discard(e)
            self._session_denied.add(e)

    def check(self, action: str, window: WindowInfo | None,
              vks: list[int] | None = None) -> Decision:
        if action not in KNOWN_ACTIONS:
            return Decision(False, "unknown_action")
        if window is None:
            # launch targets an exe, not a window: the server passes a
            # synthetic WindowInfo for the app, so None is refused here.
            if action not in ("click", "scroll"):
                return Decision(False, "no_window")
        else:
            if window.elevated and not self_is_elevated():
                return Decision(False, "elevated")
            t = self.tier(window.exe)
            cls = _window_class(window.hwnd)
            if t is Tier.DENIED or cls is None or cls.lower() in DENIED_WINDOW_CLASSES:
                return Decision(False, "denied")
            if t is Tier.CLICK_ONLY and action in _CLICK_ONLY_BLOCKED:
                return Decision(False, "click_only")
            if t is Tier.UNKNOWN:
                return Decision(False, "needs_approval")
        if action == "key" and not vks:
            return Decision(False, "forbidden_keys")
        if vks and is_forbidden(vks):
            return Decision(False, "forbidden_keys")
        return Decision(True)
