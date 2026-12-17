"""Resolve model-supplied targets (element ids / image coords) to physical points."""
from __future__ import annotations

import math
import os
import re
import threading
from dataclasses import dataclass
from typing import Any

from .capture import ScreenMap
from .uia import Element
from .windows import Rect, WindowInfo, user32, window_at


def current_rect(hwnd: int) -> Rect | None:
    """Current window rect, or None if the window no longer exists."""
    import ctypes
    from ctypes import wintypes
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
    gen: int = 0  # assigned by ObservationStore.set, monotonically increasing
    image: Any = None  # grayscale copy of the screenshot, for the coordinate-click guard


class ObservationStore:
    _KEEP = 5  # recent observations kept to map an outdated id onto the latest one

    def __init__(self) -> None:
        self._obs: Observation | None = None
        self._lock = threading.Lock()
        self._gen = 0
        self._recent: dict[int, Observation] = {}

    def set(self, obs: Observation) -> int:
        with self._lock:
            self._gen += 1
            obs.gen = self._gen
            self._obs = obs
            self._recent[self._gen] = obs
            for g in [g for g in self._recent if g <= self._gen - self._KEEP]:
                del self._recent[g]
            return self._gen

    def last(self) -> Observation | None:
        with self._lock:
            return self._obs

    def get(self, gen: int) -> Observation | None:
        with self._lock:
            return self._recent.get(gen)


@dataclass
class Resolved:
    point: tuple[int, int]  # physical
    element: Element | None
    window: WindowInfo | None
    note: str = ""  # e.g. an outdated id mapped onto the latest observation


class TargetError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


_ACTION_PATTERNS = frozenset({"invoke", "toggle", "select", "expand"})
_ID_RE = re.compile(r"^\[(\d+)\]$|^(\d+)$")
# "x:541,y:265", "541,265", "(541, 265)", "x=541 y=265"
_COORD_RE = re.compile(
    r"^\(?\s*(?:x\s*[:=]\s*)?(-?\d+(?:\.\d+)?)\s*[,; ]\s*(?:y\s*[:=]\s*)?(-?\d+(?:\.\d+)?)\s*\)?$",
    re.IGNORECASE)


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
    if at is None:
        raise _stale("nothing is at the element's position anymore; observe again")
    if win is None or at.hwnd == win.hwnd or at.pid == win.pid or at.pid == os.getpid():
        # Same app (menus, flyouts, dialogs, other windows of the process) is not "covered";
        # our own overlay is handled by the server, which moves it out of the way.
        return
    raise _stale(f'element is covered by "{at.title[:60]}" ({at.exe}); call focus_window on '
                 f'the window you want in front, or observe again')


def _retarget(target: Any, old: Observation | None, new: Observation) -> tuple[int, str] | None:
    """An id from an outdated observation, mapped onto the latest one: only when the old
    element (same role and non-empty name) matches exactly one element there. Names already
    resolve against the latest observation; points from old screenshots are never moved."""
    if old is None:
        return None
    if isinstance(target, str):
        m = _ID_RE.match(target.strip())
        if not m:
            return (None if _COORD_RE.match(target.strip()) else (target, ""))  # type: ignore[return-value]
        target = int(m.group(1) or m.group(2))
    if not isinstance(target, int) or isinstance(target, bool):
        return None
    e = old.elements.get(target)
    if e is None or not e.name.strip():
        return None
    same = [x for x in new.elements.values() if x.role == e.role and x.name == e.name]
    if len(same) != 1:
        return None
    hit = same[0]
    note = (f'note: obs={old.gen} was outdated; [{target}] {e.role} "{e.name[:40]}" is '
            f"[{hit.id}] in obs={new.gen}, so that one was used")
    return hit.id, note


def resolve(target: int | dict | str, store: ObservationStore,
            expected_gen: int | None = None) -> Resolved:
    obs = store.last()
    if obs is None:
        raise TargetError("no_observation", "no observation yet; call observe/screenshot first")
    if expected_gen is not None and expected_gen != obs.gen:
        mapped = _retarget(target, store.get(expected_gen), obs)
        if mapped is None:
            raise _stale(f"observation obs={expected_gen} is outdated (latest is obs={obs.gen}); "
                         "observe again or use an id from the latest one")
        new_id, note = mapped
        res = resolve(new_id, store)
        res.note = note
        return res
    if isinstance(target, dict):
        x, y = target.get("x"), target.get("y")
        ok = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y))
        if not ok or not (math.isfinite(x) and math.isfinite(y)):
            raise TargetError("bad_target", "coordinate target needs finite numeric x and y")
        w, h = obs.shot_map.size
        if not (0 <= x < w and 0 <= y < h):
            raise TargetError("bad_target", f"coordinate ({x}, {y}) outside screenshot {w}x{h}")
        return Resolved(obs.shot_map.to_physical(x, y), None, obs.window)
    eid: int | None = None
    if isinstance(target, int) and not isinstance(target, bool):
        eid = target
    elif isinstance(target, str):
        t = target.strip()
        m = _ID_RE.match(t)
        if m:
            eid = int(m.group(1) or m.group(2))
        elif (c := _COORD_RE.match(t)) is not None:
            return resolve({"x": float(c.group(1)), "y": float(c.group(2))}, store)
        else:
            named = [x for x in obs.elements.values() if x.name.strip().lower() == t.lower()]
            acting = [x for x in named if x.patterns & _ACTION_PATTERNS]
            if len(named) > 1 and len(acting) == 1:  # e.g. a dialog Button plus its own label Text
                named = acting
            if len(named) == 1:
                eid = named[0].id
            elif len(named) > 1:
                ids = ", ".join(str(x.id) for x in named[:8])
                raise TargetError("bad_target", f"{len(named)} elements are named {t!r} (ids "
                                  f"{ids}); pass the id")
    if eid is None:
        raise TargetError("bad_target", f"unsupported target: {target!r}; use an element id "
                          'from observe (e.g. 12) or a point {"x": 540, "y": 265} in '
                          "screenshot coordinates")
    e = obs.elements.get(eid)
    if e is None:
        ids = sorted(obs.elements)
        span = f"ids {ids[0]}..{ids[-1]}" if ids else "no element ids"
        raise _stale(f"element id {eid} is not in the latest observation obs={obs.gen} "
                     f"({span}); pick an id from it, use the element's name, or observe again")
    _check_fresh(e, obs.window)
    return Resolved(((e.rect[0] + e.rect[2]) // 2, (e.rect[1] + e.rect[3]) // 2), e, obs.window)
