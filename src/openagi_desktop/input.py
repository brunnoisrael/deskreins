"""Mouse/keyboard injection via SendInput. `_send` is the single seam to the OS."""
from __future__ import annotations

import atexit
import ctypes
import time
from ctypes import wintypes

from .capture import list_monitors, virtual_rect
from .dpi import enable_dpi_awareness
from .keys import VK_RETURN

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


def _down_key(vk: int) -> None:
    _pressed.add(vk)
    _send([_key_event(vk, False)])


def _up_key(vk: int) -> None:
    _send([_key_event(vk, True)])
    _pressed.discard(vk)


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
    _pressed.add(button)
    _send([_mouse_event(_BUTTONS[button][0])])


def _button_up(button: str) -> None:
    _send([_mouse_event(_BUTTONS[button][1])])
    _pressed.discard(button)


def click(px: int, py: int, button: str = "left", count: int = 1) -> None:
    if button not in _BUTTONS:
        raise ValueError(f"unknown button: {button!r}")
    move(px, py)
    for _ in range(count):
        _button_down(button)
        _button_up(button)
        time.sleep(0.03)


def drag(p1: tuple[int, int], p2: tuple[int, int], steps: int = 12) -> None:
    move(*p1)
    time.sleep(0.05)
    _button_down("left")
    try:
        for i in range(1, steps + 1):
            x = p1[0] + round((p2[0] - p1[0]) * i / steps)
            y = p1[1] + round((p2[1] - p1[1]) * i / steps)
            move(x, y)
            time.sleep(0.01)
        time.sleep(0.05)
    finally:
        _button_up("left")


def scroll(px: int, py: int, direction: str, amount: int) -> None:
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
    """Press keys in order, release in reverse. Always releases what it pressed."""
    try:
        for vk in vks:
            _down_key(vk)
    finally:
        for vk in reversed(vks):
            _up_key(vk)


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


def type_text(text: str) -> None:
    _send(unicode_events(text))


def release_all() -> None:
    """Release every key/button this module pressed and has not released."""
    events = []
    for item in list(_pressed):
        if isinstance(item, str):
            events.append(_mouse_event(_BUTTONS[item][1]))
        else:
            events.append(_key_event(item, True))
    _pressed.clear()
    if events:
        _send(events)


atexit.register(release_all)
