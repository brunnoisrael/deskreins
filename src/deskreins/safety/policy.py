"""App policy: every app is fully usable by default.

Gating is by consequence, not by input type (the approach of Anthropic's and OpenAI's
computer-use products): mouse, keyboard, scroll and drag are never restricted. The only
refusals here are apps the owner put in `denied_apps` and elevated windows, whose input
Windows itself drops (UIPI) unless this server also runs elevated. The one consequence
gate (typing into password fields) lives in the server.
"""
from __future__ import annotations

import ntpath
from dataclasses import dataclass
from enum import Enum

from ..config import Config
from ..windows import WindowInfo, integrity_level, self_integrity_level, self_is_elevated


class Tier(Enum):
    DENIED = "denied"
    FULL = "full"


KNOWN_ACTIONS = {"click", "click_alt", "drag", "scroll", "type", "key", "focus", "launch"}
# These act on "the focused window", so they need one.
_NEEDS_WINDOW = {"type", "key", "focus", "launch"}


@dataclass
class Decision:
    ok: bool
    reason: str = ""


def _norm(exe: str) -> str:
    return ntpath.basename((exe or "").replace("/", "\\")).lower()


class AppPolicy:
    def __init__(self, cfg: Config, config_path=None) -> None:
        self._cfg = cfg

    def tier(self, exe: str) -> Tier:
        e = _norm(exe)
        if e and e in self._cfg.denied_apps:
            return Tier.DENIED
        return Tier.FULL

    def check(self, action: str, window: WindowInfo | None,
              vks: list[int] | None = None) -> Decision:
        if action not in KNOWN_ACTIONS:
            return Decision(False, "unknown_action")
        if action == "key" and not vks:
            return Decision(False, "bad_keys")
        if window is None:
            if action in _NEEDS_WINDOW:
                return Decision(False, "no_window")
            return Decision(True)
        if self.tier(window.exe) is Tier.DENIED:
            return Decision(False, "denied")
        if window.elevated and not self_is_elevated():
            return Decision(False, "elevated")
        if window.pid:
            target_il = integrity_level(window.pid)
            if target_il is not None and target_il > self_integrity_level():
                return Decision(False, "elevated")
        return Decision(True)
