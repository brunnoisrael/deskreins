"""Resolve model-supplied targets (element ids / image coords) to physical points."""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from .capture import ScreenMap
from .uia import Element
from .windows import Rect, WindowInfo, user32, window_at


def current_rect(hwnd: int) -> Rect | None:
    """Current window rect, or None if the window no longer exists."""
    from ctypes import wintypes
    import ctypes
    if not user32.IsWindow(hwnd):
        return None
    r = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom)


@dataclass
class Observation:
    shot_map: ScreenMap
    elements: dict[int, Element]
    window: WindowInfo | None
    taken_at: float


class ObservationStore:
    def __init__(self) -> None:
        self._obs: Observation | None = None
        self._lock = threading.Lock()

    def set(self, obs: Observation) -> None:
        with self._lock:
            self._obs = obs

    def last(self) -> Observation | None:
        with self._lock:
            return self._obs


@dataclass
class Resolved:
    point: tuple[int, int]  # physical
    element: Element | None
    window: WindowInfo | None


class TargetError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


_ID_RE = re.compile(r"^\[(\d+)\]$|^(\d+)$")


def _stale(msg: str = "element is stale; observe again") -> TargetError:
    return TargetError("stale_target", msg)


def _check_fresh(e: Element, win: WindowInfo | None) -> None:
    hwnd = win.hwnd if win is not None else e.hwnd
    rect = current_rect(hwnd)
    if rect is None:
        raise _stale("window no longer exists; observe again")
    if win is not None and tuple(rect) != tuple(win.rect):
        raise _stale("window moved since last observe; observe again")
    cx, cy = (e.rect[0] + e.rect[2]) // 2, (e.rect[1] + e.rect[3]) // 2
    at = window_at(cx, cy)
    if at is None or (win is not None and at.hwnd != win.hwnd):
        raise _stale("element is covered by another window; observe again")


def resolve(target: int | dict | str, store: ObservationStore) -> Resolved:
    obs = store.last()
    if obs is None:
        raise TargetError("no_observation", "no observation yet; call observe/screenshot first")
    if isinstance(target, dict):
        x, y = target.get("x"), target.get("y")
        ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y))
        if not ok:
            raise TargetError("bad_target", "coordinate target needs numeric x and y")
        return Resolved(obs.shot_map.to_physical(x, y), None, obs.window)
    eid: int | None = None
    if isinstance(target, int) and not isinstance(target, bool):
        eid = target
    elif isinstance(target, str):
        m = _ID_RE.match(target.strip())
        if m:
            eid = int(m.group(1) or m.group(2))
    if eid is None:
        raise TargetError("bad_target", f"unsupported target: {target!r}")
    e = obs.elements.get(eid)
    if e is None:
        raise _stale("element id is not from the latest observation; observe again")
    _check_fresh(e, obs.window)
    return Resolved(((e.rect[0] + e.rect[2]) // 2, (e.rect[1] + e.rect[3]) // 2), e, obs.window)
