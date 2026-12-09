"""UI Automation snapshot of a window: numbered elements, text summary."""
from __future__ import annotations

import threading
from dataclasses import dataclass

from .capture import ScreenMap
from .dpi import enable_dpi_awareness
from .windows import WindowInfo

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class Element:
    id: int
    name: str
    role: str
    rect: Rect  # physical l, t, r, b
    patterns: frozenset  # subset of {"invoke","toggle","value","select","expand","scroll"}
    is_password: bool
    enabled: bool
    hwnd: int


_ROLES = {
    50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
    50007: "ListItem", 50008: "List", 50011: "MenuItem", 50013: "RadioButton",
    50015: "Slider", 50016: "Spinner", 50018: "Tab", 50019: "TabItem", 50020: "Text",
    50023: "Tree", 50024: "TreeItem", 50028: "DataGrid", 50029: "DataItem",
    50030: "Document", 50031: "SplitButton", 50035: "HeaderItem",
}
# Pane/Group/Custom/etc. are structural; only kept when they expose a pattern (see _keep).
_PATTERN_PROPS = {
    30031: "invoke", 30041: "toggle", 30043: "value", 30036: "select",
    30028: "expand", 30034: "scroll",
}
_P_NAME, _P_TYPE, _P_RECT, _P_OFF, _P_ENABLED, _P_PWD = 30005, 30003, 30001, 30022, 30010, 30019


def _walk(window: WindowInfo, max_elements: int, out: list, stop: threading.Event) -> None:
    import comtypes
    import comtypes.client

    inited = False
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        inited = True
    except OSError:
        pass  # thread already has an apartment (RPC_E_CHANGED_MODE); use it
    try:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uc

        ua = comtypes.client.CreateObject(uc.CUIAutomation8, interface=uc.IUIAutomation)
        req = ua.CreateCacheRequest()
        for pid in (_P_NAME, _P_TYPE, _P_RECT, _P_OFF, _P_ENABLED, _P_PWD, *_PATTERN_PROPS):
            req.AddProperty(pid)
        walker = ua.ControlViewWalker
        root = ua.ElementFromHandleBuildCache(window.hwnd, req)
        stack = [root]
        budget = 5000
        while stack and not stop.is_set() and len(out) < max_elements and budget > 0:
            el = stack.pop()
            budget -= 1
            if el is not root:
                item = _read(el, window.hwnd)
                if item is not None:
                    out.append(item)
            kids = []
            try:
                child = walker.GetFirstChildElementBuildCache(el, req)
                while child and len(kids) < 500:
                    kids.append(child)
                    child = walker.GetNextSiblingElementBuildCache(child, req)
            except Exception:
                pass
            stack.extend(reversed(kids))
    except Exception:
        pass
    finally:
        if inited:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def _read(el, hwnd: int):
    try:
        if el.GetCachedPropertyValue(_P_OFF):
            return None
        role = _ROLES.get(int(el.GetCachedPropertyValue(_P_TYPE)))
        name = el.GetCachedPropertyValue(_P_NAME) or ""
        rc = el.CachedBoundingRectangle
        l, t, rr, b = int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        if rr <= l or b <= t:
            return None
        pats = frozenset(n for pid, n in _PATTERN_PROPS.items()
                         if el.GetCachedPropertyValue(pid) is True)
        if role is None:
            return None
        return (name, role, (l, t, rr, b), pats,
                bool(el.GetCachedPropertyValue(_P_PWD)),
                bool(el.GetCachedPropertyValue(_P_ENABLED)), hwnd)
    except Exception:
        return None


def snapshot(window: WindowInfo, max_elements: int = 300, timeout_s: float = 2.0) -> list[Element]:
    enable_dpi_awareness()
    raw: list = []
    stop = threading.Event()
    th = threading.Thread(target=_walk, args=(window, max_elements, raw, stop), daemon=True)
    th.start()
    th.join(timeout_s)
    stop.set()
    items = sorted(list(raw), key=lambda x: (x[2][1], x[2][0]))[:max_elements]
    return [Element(i, *it) for i, it in enumerate(items, 1)]


def summarize(elements: list[Element], window: WindowInfo, shot_map: ScreenMap) -> str:
    lines = [f'window: "{window.title}" ({window.exe})']
    for e in elements:
        cx, cy = (e.rect[0] + e.rect[2]) // 2, (e.rect[1] + e.rect[3]) // 2
        x, y = shot_map.to_image(cx, cy)
        pats = ",".join(sorted(e.patterns))
        flags = "" if e.enabled else " disabled"
        lines.append(f'[{e.id}] {e.role} "{e.name}" @({x},{y}) {{{pats}}}{flags}')
    return "\n".join(lines)
