"""UI Automation snapshot of a window: numbered elements, text summary."""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

from .capture import ScreenMap
from .dpi import enable_dpi_awareness
from .windows import WindowInfo

Rect = tuple[int, int, int, int]

log = logging.getLogger(__name__)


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
# Names for every other UIA control type; used for elements kept because they expose a pattern
# (e.g. clickable Custom/Pane in Electron UIs) or are named ScrollBar/Menu/ToolBar/Image.
_OTHER_TYPES = {
    50001: "Calendar", 50006: "Image", 50009: "Menu", 50010: "MenuBar", 50012: "ProgressBar",
    50014: "ScrollBar", 50017: "StatusBar", 50021: "ToolBar", 50022: "ToolTip", 50025: "Custom",
    50026: "Group", 50027: "Thumb", 50032: "Window", 50033: "Pane", 50034: "Header",
    50036: "Table", 50037: "TitleBar", 50038: "Separator", 50039: "SemanticZoom",
    50040: "AppBar",
}
_NAMED_ONLY = {"ScrollBar", "Menu", "ToolBar", "Image"}
_PATTERN_PROPS = {
    30031: "invoke", 30041: "toggle", 30043: "value", 30036: "select",
    30028: "expand", 30034: "scroll",
}
_P_NAME, _P_TYPE, _P_RECT, _P_OFF, _P_ENABLED, _P_PWD = 30005, 30003, 30001, 30022, 30010, 30019
_MAX_NAME = 80


def classify(control_type: int, name: str, patterns: frozenset) -> str | None:
    """Role to report for an element, or None to drop it."""
    role = _ROLES.get(control_type)
    if role:
        return role
    other = _OTHER_TYPES.get(control_type, f"Control{control_type}")
    if patterns:
        return other
    if other in _NAMED_ONLY and name.strip():
        return other
    return None


_warm_lock = threading.Lock()
_warm_done = False


def _warm_up() -> None:
    """Generate/load the comtypes UIA module once (can take seconds on a fresh install)."""
    global _warm_done
    with _warm_lock:
        if _warm_done:
            return
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient  # noqa: F401

        _warm_done = True


def _walk(window: WindowInfo, max_elements: int, out: list, stop: threading.Event,
          state: dict) -> None:
    import comtypes
    import comtypes.client

    inited = False
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        inited = True
    except OSError:
        pass  # thread already has an apartment (RPC_E_CHANGED_MODE); use it
    try:
        from comtypes.gen import UIAutomationClient as uc

        ua = comtypes.client.CreateObject(uc.CUIAutomation8, interface=uc.IUIAutomation)
        req = ua.CreateCacheRequest()
        for pid in (_P_NAME, _P_TYPE, _P_RECT, _P_OFF, _P_ENABLED, _P_PWD, *_PATTERN_PROPS):
            req.AddProperty(pid)
        walker = ua.ControlViewWalker
        root = ua.ElementFromHandleBuildCache(window.hwnd, req)
        stack = [root]
        budget = 5000
        while stack and not stop.is_set():
            if len(out) >= max_elements:
                state["partial"] = "max_elements"
                break
            if budget <= 0:
                state["partial"] = "budget"
                break
            el = stack.pop()
            budget -= 1
            if el is not root:
                item = _read(el, window.hwnd)
                if item is not None:
                    out.append(item)
            kids = []
            try:
                child = walker.GetFirstChildElementBuildCache(el, req)
                while child and len(kids) < 500 and not stop.is_set():
                    kids.append(child)
                    child = walker.GetNextSiblingElementBuildCache(child, req)
            except Exception:
                log.debug("UIA child enumeration failed", exc_info=True)
            stack.extend(reversed(kids))
    except Exception:
        log.warning("UIA walk failed for hwnd %s", window.hwnd, exc_info=True)
        state["partial"] = "error"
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
        name = el.GetCachedPropertyValue(_P_NAME) or ""
        rc = el.CachedBoundingRectangle
        l, t, rr, b = int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
        if rr <= l or b <= t:
            return None
        pats = frozenset(n for pid, n in _PATTERN_PROPS.items()
                         if el.GetCachedPropertyValue(pid) is True)
        role = classify(int(el.GetCachedPropertyValue(_P_TYPE)), name, pats)
        if role is None:
            return None
        return (name, role, (l, t, rr, b), pats,
                bool(el.GetCachedPropertyValue(_P_PWD)),
                bool(el.GetCachedPropertyValue(_P_ENABLED)), hwnd)
    except Exception:
        log.debug("UIA element read failed", exc_info=True)
        return None


_MIN_VISIBLE_PX = 4


def clip_to_window(raw: list, wrect) -> list:
    """Clip element rects to the window: a web page's elements below the viewport are reported
    on-screen by some browsers, and their centers would land on the taskbar or another app."""
    out = []
    for it in raw:
        l, t, r, b = it[2]
        l, t, r, b = max(l, wrect[0]), max(t, wrect[1]), min(r, wrect[2]), min(b, wrect[3])
        if r - l < _MIN_VISIBLE_PX or b - t < _MIN_VISIBLE_PX:
            continue
        out.append((*it[:2], (l, t, r, b), *it[3:]))
    return out


class Snapshot(list):
    """list[Element] plus `partial`: None, or "timeout"/"max_elements"/"budget"/"error"."""

    partial: str | None = None


def snapshot(window: WindowInfo, max_elements: int = 300, timeout_s: float = 2.0) -> Snapshot:
    enable_dpi_awareness()
    try:
        _warm_up()  # outside the timeout budget
    except Exception:
        log.warning("UIA warm-up failed", exc_info=True)
        res = Snapshot()
        res.partial = "error"
        return res
    raw: list = []
    state: dict = {}
    stop = threading.Event()
    th = threading.Thread(target=_walk, args=(window, max_elements, raw, stop, state), daemon=True)
    th.start()
    th.join(timeout_s)
    timed_out = th.is_alive()
    stop.set()
    items = sorted(clip_to_window(list(raw), window.rect), key=lambda x: (x[2][1], x[2][0]))[:max_elements]
    res = Snapshot(Element(i, *it) for i, it in enumerate(items, 1))
    res.partial = "timeout" if timed_out else state.get("partial")
    return res


def _automation():
    """A fresh IUIAutomation on the calling (worker) thread."""
    import comtypes.client
    from comtypes.gen import UIAutomationClient as uc

    return comtypes.client.CreateObject(uc.CUIAutomation8, interface=uc.IUIAutomation)


def _query_bool(fn, timeout_s: float) -> bool | None:
    """Run fn(automation) on a COM worker thread; None on error or timeout (never hangs)."""
    out = _query(fn, timeout_s)
    return None if out is None else bool(out)


def _query(fn, timeout_s: float):
    """Run fn(automation) on a COM worker thread; its result, or None on error or timeout."""
    try:
        _warm_up()
    except Exception:
        log.warning("UIA warm-up failed", exc_info=True)
        return None
    box: list = []

    def work() -> None:
        import comtypes

        inited = False
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            inited = True
        except OSError:
            pass
        try:
            box.append(fn(_automation()))
        except Exception:
            log.debug("UIA query failed", exc_info=True)
        finally:
            if inited:
                try:
                    comtypes.CoUninitialize()
                except Exception:
                    pass

    th = threading.Thread(target=work, name="oad-uia-query", daemon=True)
    th.start()
    th.join(timeout_s)
    return box[0] if box and not th.is_alive() else None


def focused_is_password(timeout_s: float = 1.0) -> bool | None:
    """Is the element with keyboard focus a password field? None when the query failed."""
    enable_dpi_awareness()
    return _query_bool(lambda ua: ua.GetFocusedElement().CurrentIsPassword, timeout_s)


_MAX_VALUE = 400


def focused_info(timeout_s: float = 1.0) -> tuple[str, str, str | None, bool] | None:
    """(role, name, value, is_password) of the element with keyboard focus, or None.

    `value` is the ValuePattern text (None when the element does not expose one, and never
    read from a password field), cut to a few hundred characters: enough to confirm that
    typed text landed where it was meant to."""
    enable_dpi_awareness()

    def q(ua):
        from comtypes.gen import UIAutomationClient as uc

        el = ua.GetFocusedElement()
        role = _ROLES.get(el.CurrentControlType) or _OTHER_TYPES.get(el.CurrentControlType, "Control")
        pwd = bool(el.CurrentIsPassword)
        value = None
        if not pwd and el.GetCurrentPropertyValue(_P_HAS_VALUE):
            vp = el.GetCurrentPattern(_VALUE_PATTERN).QueryInterface(uc.IUIAutomationValuePattern)
            value = (vp.CurrentValue or "")[:_MAX_VALUE]
        return (role, el.CurrentName or "", value, pwd)
    return _query(q, timeout_s)


def point_is_password(px: int, py: int, timeout_s: float = 1.0) -> bool | None:
    """Is the element at physical point (px, py) a password field? None when the query failed."""
    enable_dpi_awareness()

    def q(ua):
        from comtypes.gen import UIAutomationClient as uc

        return ua.ElementFromPoint(uc.tagPOINT(int(px), int(py))).CurrentIsPassword
    return _query_bool(q, timeout_s)


_INVOKE_PATTERN = 10000
_VALUE_PATTERN = 10002
_EXPAND_PATTERN = 10005
_SELECT_PATTERN = 10010
_TOGGLE_PATTERN = 10015
_P_HAS_INVOKE = 30031
_P_HAS_EXPAND = 30028
_P_HAS_SELECT = 30036
_P_HAS_TOGGLE = 30041
_P_HAS_VALUE = 30043
_PARENT_HOPS = 3


def _find_at_point(ua, point: tuple[int, int], name: str, prop_ids: tuple[int, ...]):
    from comtypes.gen import UIAutomationClient as uc

    el = ua.ElementFromPoint(uc.tagPOINT(int(point[0]), int(point[1])))
    walker = ua.ControlViewWalker
    found = None
    for _ in range(_PARENT_HOPS + 1):
        if el is None:
            break
        if any(el.GetCurrentPropertyValue(pid) for pid in prop_ids):
            if found is None or (name and (el.CurrentName or "") == name):
                found = el
            if not name or (el.CurrentName or "") == name:
                break
        el = walker.GetParentElement(el)
    return found


def background_act(point: tuple[int, int], name: str, patterns: frozenset[str],
                   timeout_s: float = 3.0) -> str | None:
    """Execute an element action in the background using UIA patterns.

    Tries Invoke -> Toggle -> SelectionItem -> ExpandCollapse in order.
    Returns the route string (e.g. 'uia:invoke') or None when UIA could not perform it.
    """
    enable_dpi_awareness()
    ladder = (
        ("invoke", _P_HAS_INVOKE, _INVOKE_PATTERN),
        ("toggle", _P_HAS_TOGGLE, _TOGGLE_PATTERN),
        ("select", _P_HAS_SELECT, _SELECT_PATTERN),
        ("expand", _P_HAS_EXPAND, _EXPAND_PATTERN),
    )
    wanted = [item for item in ladder if not patterns or item[0] in patterns]
    if not wanted:
        return None

    def q(ua):
        from comtypes.gen import UIAutomationClient as uc

        found = _find_at_point(ua, point, name, tuple(p[1] for p in wanted))
        if found is None:
            return None
        for pname, pid, pat_id in wanted:
            if not found.GetCurrentPropertyValue(pid):
                continue
            if pname == "invoke":
                found.GetCurrentPattern(pat_id).QueryInterface(uc.IUIAutomationInvokePattern).Invoke()
                return "uia:invoke"
            if pname == "toggle":
                found.GetCurrentPattern(pat_id).QueryInterface(uc.IUIAutomationTogglePattern).Toggle()
                return "uia:toggle"
            if pname == "select":
                found.GetCurrentPattern(pat_id).QueryInterface(uc.IUIAutomationSelectionItemPattern).Select()
                return "uia:select"
            if pname == "expand":
                ep = found.GetCurrentPattern(pat_id).QueryInterface(uc.IUIAutomationExpandCollapsePattern)
                if ep.CurrentExpandCollapseState == 1:  # Expanded
                    ep.Collapse()
                else:
                    ep.Expand()
                return "uia:expand"
        return None

    return _query(q, timeout_s)


def _win32_invoke_menu(hwnd: int, path: list[str]) -> str | None:
    """Fallback for classic Win32 HMENU: walk GetMenu/GetSubMenu and PostMessage WM_COMMAND."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetMenu.argtypes = [wintypes.HWND]
    user32.GetMenu.restype = wintypes.HMENU
    user32.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
    user32.GetSubMenu.restype = wintypes.HMENU
    user32.GetMenuItemCount.argtypes = [wintypes.HMENU]
    user32.GetMenuItemCount.restype = ctypes.c_int
    user32.GetMenuItemID.argtypes = [wintypes.HMENU, ctypes.c_int]
    user32.GetMenuItemID.restype = wintypes.UINT
    user32.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
    user32.GetMenuStringW.restype = ctypes.c_int

    hmenu = user32.GetMenu(hwnd)
    if not hmenu:
        return None
    _MF_BYPOSITION = 0x0400
    _WM_COMMAND = 0x0111
    for depth, segment in enumerate(path):
        want = segment.strip().lower()
        count = user32.GetMenuItemCount(hmenu)
        matched_idx = -1
        for i in range(max(0, count)):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetMenuStringW(hmenu, i, buf, 256, _MF_BYPOSITION)
            # Strip Win32 '&' mnemonics and '\tShortcut' suffix
            label = buf.value.split("\t", 1)[0].replace("&", "").strip().lower()
            if label == want:
                matched_idx = i
                break
        if matched_idx < 0:
            return None
        if depth < len(path) - 1:
            hmenu = user32.GetSubMenu(hmenu, matched_idx)
            if not hmenu:
                return None
        else:
            cmd_id = user32.GetMenuItemID(hmenu, matched_idx)
            if cmd_id == 0xFFFFFFFF or cmd_id == 0:
                return None
            if user32.PostMessageW(hwnd, _WM_COMMAND, cmd_id, 0):
                return "win32:menu"
            return None
    return None


def invoke_menu(hwnd: int, path: list[str], timeout_s: float = 4.0) -> str | None:
    """Invoke a menu item by path (e.g. ['File', 'Save']) in `hwnd` via UIA or Win32 WM_COMMAND."""
    if not path:
        return None
    enable_dpi_awareness()

    def q(ua):
        from comtypes.gen import UIAutomationClient as uc

        root = ua.ElementFromHandle(hwnd)
        if root is None:
            return None
        walker = ua.ControlViewWalker
        cur = root
        for depth, segment in enumerate(path):
            want = segment.strip().lower()
            # BFS up to 300 nodes under `cur` to find a MenuItem matching `want`
            queue = [cur]
            target_el = None
            visited = 0
            while queue and visited < 300:
                node = queue.pop(0)
                visited += 1
                if node is not cur:
                    try:
                        cname = (node.CurrentName or "").split("\t", 1)[0].replace("&", "").strip().lower()
                        ctype = int(node.CurrentControlType)
                        if ctype == 50011 and cname == want:  # MenuItem
                            target_el = node
                            break
                    except Exception:
                        pass
                try:
                    ch = walker.GetFirstChildElement(node)
                    while ch is not None:
                        queue.append(ch)
                        ch = walker.GetNextSiblingElement(ch)
                except Exception:
                    pass
            if target_el is None:
                return None
            if depth < len(path) - 1:
                if target_el.GetCurrentPropertyValue(_P_HAS_EXPAND):
                    target_el.GetCurrentPattern(_EXPAND_PATTERN).QueryInterface(
                        uc.IUIAutomationExpandCollapsePattern).Expand()
                elif target_el.GetCurrentPropertyValue(_P_HAS_INVOKE):
                    target_el.GetCurrentPattern(_INVOKE_PATTERN).QueryInterface(
                        uc.IUIAutomationInvokePattern).Invoke()
                cur = target_el
            else:
                if target_el.GetCurrentPropertyValue(_P_HAS_INVOKE):
                    target_el.GetCurrentPattern(_INVOKE_PATTERN).QueryInterface(
                        uc.IUIAutomationInvokePattern).Invoke()
                    return "uia:menu"
                if target_el.GetCurrentPropertyValue(_P_HAS_SELECT):
                    target_el.GetCurrentPattern(_SELECT_PATTERN).QueryInterface(
                        uc.IUIAutomationSelectionItemPattern).Select()
                    return "uia:menu"
                if target_el.GetCurrentPropertyValue(_P_HAS_TOGGLE):
                    target_el.GetCurrentPattern(_TOGGLE_PATTERN).QueryInterface(
                        uc.IUIAutomationTogglePattern).Toggle()
                    return "uia:menu"
                return None
        return None

    route = _query(q, timeout_s)
    if route is not None:
        return route
    return _win32_invoke_menu(hwnd, path)


def set_value(point: tuple[int, int], name: str, text: str, timeout_s: float = 3.0):
    """Set the value of the field at physical `point` through the UIA ValuePattern (no typing,
    no clipboard, caret position irrelevant) and read it back.

    Returns ("ok", value_read_back), ("read_only", None), or None when UIA could not do it.
    The element at the point may be a child (a caret or a label inside the edit), so the first
    ancestor (up to a few hops) that has a value pattern is used, preferring `name`.
    """
    enable_dpi_awareness()

    def q(ua):
        from comtypes.gen import UIAutomationClient as uc

        el = ua.ElementFromPoint(uc.tagPOINT(int(point[0]), int(point[1])))
        walker = ua.ControlViewWalker
        found = None
        for _ in range(_PARENT_HOPS + 1):
            if el is None:
                break
            if el.GetCurrentPropertyValue(_P_HAS_VALUE):
                if found is None or (name and (el.CurrentName or "") == name):
                    found = el
                if not name or (el.CurrentName or "") == name:
                    break
            el = walker.GetParentElement(el)
        if found is None:
            return None
        vp = found.GetCurrentPattern(_VALUE_PATTERN).QueryInterface(uc.IUIAutomationValuePattern)
        if vp.CurrentIsReadOnly:
            return ("read_only", None)
        vp.SetValue(text)
        try:
            after = vp.CurrentValue
        except Exception:
            after = None
        return ("ok", after)
    return _query(q, timeout_s)


def center_in_image(e: Element, shot_map: ScreenMap) -> tuple[int, int] | None:
    """Image coords of the element center, or None when it falls outside the image."""
    cx, cy = (e.rect[0] + e.rect[2]) // 2, (e.rect[1] + e.rect[3]) // 2
    x, y = shot_map.to_image(cx, cy)
    if 0 <= x < shot_map.size[0] and 0 <= y < shot_map.size[1]:
        return x, y
    return None


def _clean_name(name: str) -> str:
    name = " ".join(name.split()).replace('"', "'")
    return name if len(name) <= _MAX_NAME else name[:_MAX_NAME - 1] + "\u2026"


def summarize(elements: list[Element], window: WindowInfo, shot_map: ScreenMap,
              partial: str | None = None) -> str:
    lines = [f'window: "{_clean_name(window.title)}" ({window.exe})']
    if partial:
        lines.append(f"(partial: {partial})")
    for e in elements:
        pos = center_in_image(e, shot_map)
        if pos is None:
            continue
        pats = ",".join(sorted(e.patterns))
        flags = "" if e.enabled else " disabled"
        lines.append(f'[{e.id}] {e.role} "{_clean_name(e.name)}" @({pos[0]},{pos[1]}) '
                     f'{{{pats}}}{flags}')
    return "\n".join(lines)
