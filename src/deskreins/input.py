"""Mouse/keyboard injection via SendInput. `_send` is the single seam to the OS.

Cleanup limits: `release_all` runs on `atexit` and on stop, but a hard kill
(TerminateProcess) skips atexit and cannot be cleaned up by the dying process.
The mitigation is `release_stale()`, which the server calls at start: it sends
key-up/button-up for modifiers and mouse buttons that the OS still reports as down.
"""
from __future__ import annotations

import atexit
import ctypes
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

from .capture import list_monitors, virtual_rect
from .dpi import enable_dpi_awareness
from .keys import VK_CONTROL, VK_LWIN, VK_MENU, VK_RETURN, VK_RWIN, VK_SHIFT

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x0020, 0x0040
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
WHEEL_DELTA = 120

_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}
_BUTTONS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


# Keys / buttons pressed by this module and not yet released. Ints are VKs, strs are buttons.
_pressed: set = set()
_lock = threading.RLock()  # guards _pressed and compound actions


def _send(events: list[INPUT]) -> None:
    """The only place that calls SendInput."""
    if not events:
        return
    arr = (INPUT * len(events))(*events)
    n = ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))
    if n != len(events):
        raise OSError(f"SendInput injected {n}/{len(events)} events (blocked by UIPI?)")


def _key_event(vk: int, up: bool) -> INPUT:
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0)
    return INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags))


def _is_keyup(ev: INPUT, vk: int) -> bool:
    return (
        ev.type == INPUT_KEYBOARD
        and ev.ki.wVk == vk
        and bool(ev.ki.dwFlags & KEYEVENTF_KEYUP)
        and not ev.ki.dwFlags & KEYEVENTF_UNICODE
    )


def _track_down(item, event: INPUT) -> None:
    with _lock:
        _pressed.add(item)  # tracked before sending: a partial failure must still be releasable
        try:
            _send([event])
        except BaseException:
            _pressed.discard(item)
            raise


def _track_up(item, event: INPUT) -> None:
    with _lock:
        _send([event])  # on failure the item stays tracked for a retry
        _pressed.discard(item)


def _down_key(vk: int) -> None:
    _track_down(vk, _key_event(vk, False))


def _up_key(vk: int) -> None:
    _track_up(vk, _key_event(vk, True))


def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    return INPUT(
        type=INPUT_MOUSE,
        mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=data & 0xFFFFFFFF, dwFlags=flags),
    )


def _normalize(px: int, py: int, vrect=None) -> tuple[int, int]:
    """Physical pixel -> 0..65535 over the virtual desktop."""
    if vrect is None:
        enable_dpi_awareness()
        vrect = virtual_rect(list_monitors())
    l, t, r, b = vrect
    w, h = max(1, r - l - 1), max(1, b - t - 1)
    nx = round((px - l) * 65535 / w)
    ny = round((py - t) * 65535 / h)
    return min(65535, max(0, nx)), min(65535, max(0, ny))


_ABS = MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_MOVE


def _move_event(px: int, py: int) -> INPUT:
    nx, ny = _normalize(px, py)
    return _mouse_event(_ABS, nx, ny)


def move(px: int, py: int) -> None:
    _send([_move_event(px, py)])


def _button_down(button: str) -> None:
    _track_down(button, _mouse_event(_BUTTONS[button][0]))


def _button_up(button: str) -> None:
    _track_up(button, _mouse_event(_BUTTONS[button][1]))


def click(px: int, py: int, button: str = "left", count: int = 1) -> None:
    if button not in _BUTTONS:
        raise ValueError(f"unknown button: {button!r}")
    with _lock:
        move(px, py)
        for _ in range(count):
            _button_down(button)
            _button_up(button)
            time.sleep(0.03)


def drag(p1: tuple[int, int], p2: tuple[int, int], steps: int = 12,
         should_abort: Callable[[], bool] | None = None) -> bool:
    """Left-drag p1 -> p2. `should_abort` is checked before each step; if it returns True the
    drag stops where it is (button still released) and False is returned."""
    with _lock:
        move(*p1)
        time.sleep(0.05)
        _button_down("left")
        try:
            for i in range(1, steps + 1):
                if should_abort is not None and should_abort():
                    return False
                x = p1[0] + round((p2[0] - p1[0]) * i / steps)
                y = p1[1] + round((p2[1] - p1[1]) * i / steps)
                move(x, y)
                time.sleep(0.01)
            time.sleep(0.05)
            return True
        finally:
            _button_up("left")


def scroll(px: int, py: int, direction: str, amount: int) -> None:
    with _lock:
        _scroll(px, py, direction, amount)


def _scroll(px: int, py: int, direction: str, amount: int) -> None:
    move(px, py)
    if direction in ("up", "down"):
        delta = WHEEL_DELTA * amount * (1 if direction == "up" else -1)
        _send([_mouse_event(MOUSEEVENTF_WHEEL, data=delta)])
    elif direction in ("left", "right"):
        delta = WHEEL_DELTA * amount * (1 if direction == "right" else -1)
        _send([_mouse_event(MOUSEEVENTF_HWHEEL, data=delta)])
    else:
        raise ValueError(f"unknown scroll direction: {direction!r}")


def press(vks: list[int]) -> None:
    """Press keys in order, release in reverse.

    Releases exactly the keys it
    pressed, continuing past failures; re-raises the first error.
    """
    errors: list[BaseException] = []
    with _lock:
        pressed_here: list[int] = []
        try:
            for vk in vks:
                _down_key(vk)
                pressed_here.append(vk)
        except Exception as e:
            errors.append(e)
        for vk in reversed(pressed_here):
            try:
                _up_key(vk)
            except Exception as e:
                errors.append(e)
    if errors:
        raise errors[0]


def unicode_events(text: str) -> list[INPUT]:
    events: list[INPUT] = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in text:
        if ch == "\n":
            events += [_key_event(VK_RETURN, False), _key_event(VK_RETURN, True)]
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i : i + 2], "little")
            for up in (False, True):
                flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0)
                events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=0, wScan=unit, dwFlags=flags)))
    return events


PASTE_MIN_CHARS = 9   # longer non-secret text is pasted: one atomic insert
CHAR_GAP_S = 0.025    # WinUI apps (new Notepad) scramble characters sent faster than ~15 ms apart
PASTE_SETTLE_S = 0.4  # the app reads the clipboard on WM_PASTE; restore only after that
VK_V = 0x56


def _type_paced(text: str) -> None:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for i, ch in enumerate(text):
        if i:
            time.sleep(CHAR_GAP_S)
        _send(unicode_events(ch))


def _paste(text: str) -> bool:
    from . import clipboard
    try:
        saved = clipboard.swap_text(text)
    except OSError:
        return False
    try:
        press([VK_CONTROL, VK_V])
        time.sleep(PASTE_SETTLE_S)
    finally:
        try:
            clipboard.restore(saved)
        except OSError:
            pass  # the paste already happened; losing the old clipboard is not worth failing it
    return True


def type_text(text: str, secret: bool = False) -> None:
    """Enter text into the focused control.

    Long text is pasted (clipboard saved and restored, kept out of Win+V history); short text
    and anything `secret` (passwords never touch the clipboard) is typed one character at a time
    with a small gap, because several apps drop or repeat characters that arrive in a burst.
    """
    with _lock:
        if not secret and len(text) >= PASTE_MIN_CHARS and _paste(text):
            return
        _type_paced(text)


def release_all() -> None:
    """Release every key/button this module pressed and has not released.

    Sends first and discards only what was released; if the send raises, state is kept for retry.
    """
    with _lock:
        items = list(_pressed)
        if not items:
            return
        events = [
            _mouse_event(_BUTTONS[i][1]) if isinstance(i, str) else _key_event(i, True) for i in items
        ]
        _send(events)
        _pressed.difference_update(items)


def _atexit_release() -> None:
    try:
        release_all()
    except BaseException:
        pass


_STALE_KEYS = (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN)
_STALE_BUTTONS = {0x01: "left", 0x02: "right", 0x04: "middle"}


def _async_down(vk: int) -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def release_stale() -> list[int]:
    """Release modifiers/buttons the OS reports down (e.g. left by a hard-killed predecessor).

    Returns the VK codes released (mouse buttons as VK_LBUTTON=1, VK_RBUTTON=2, VK_MBUTTON=4).
    """
    released: list[int] = []
    with _lock:
        events = []
        for vk in _STALE_KEYS:
            if _async_down(vk):
                events.append(_key_event(vk, True))
                released.append(vk)
        for vk, name in _STALE_BUTTONS.items():
            if _async_down(vk):
                events.append(_mouse_event(_BUTTONS[name][1]))
                released.append(vk)
        if events:
            _send(events)
    return released


_POST_BUTTONS = {
    "left": (0x0201, 0x0202, 0x0203, 0x0001),    # WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, MK_LBUTTON
    "right": (0x0204, 0x0205, 0x0206, 0x0002),   # WM_RBUTTONDOWN, WM_RBUTTONUP, WM_RBUTTONDBLCLK, MK_RBUTTON
    "middle": (0x0207, 0x0208, 0x0209, 0x0010),  # WM_MBUTTONDOWN, WM_MBUTTONUP, WM_MBUTTONDBLCLK, MK_MBUTTON
}


def post_click(hwnd: int, px: int, py: int, button: str = "left", count: int = 1) -> bool:
    """Click a classic Win32 control in the background via PostMessageW (no cursor move, no focus)."""
    if button not in _POST_BUTTONS or not hwnd:
        return False
    enable_dpi_awareness()
    user32 = ctypes.windll.user32
    if not user32.IsWindow(hwnd):
        return False
    pt = wintypes.POINT(int(px), int(py))
    child = user32.WindowFromPoint(pt)
    same_root = child and (child == hwnd or user32.GetAncestor(child, 2) == user32.GetAncestor(hwnd, 2))
    target = child if same_root else hwnd
    if not user32.ScreenToClient(target, ctypes.byref(pt)):
        return False
    lparam = ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF)
    down, up, dbl, mk = _POST_BUTTONS[button]
    for i in range(count):
        msg_down = dbl if (i > 0 and i % 2 == 1) else down
        if not user32.PostMessageW(target, msg_down, mk, lparam):
            return False
        if not user32.PostMessageW(target, up, 0, lparam):
            return False
    return True


atexit.register(_atexit_release)
