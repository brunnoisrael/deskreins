"""Key spec parsing ("ctrl+shift+s" -> VK codes). Every key, including Win, may be sent."""
from __future__ import annotations

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # alt
VK_PAUSE = 0x13
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_INSERT = 0x2D
VK_DELETE = 0x2E
VK_LWIN = 0x5B
VK_RWIN = 0x5C

_MODIFIERS = {
    "ctrl": VK_CONTROL, "control": VK_CONTROL, "alt": VK_MENU, "option": VK_MENU,
    "shift": VK_SHIFT, "win": VK_LWIN, "lwin": VK_LWIN, "rwin": VK_RWIN, "windows": VK_LWIN,
    "meta": VK_LWIN, "super": VK_LWIN, "cmd": VK_LWIN, "command": VK_LWIN,
}
_NAMED = {
    "enter": VK_RETURN, "tab": VK_TAB, "esc": VK_ESCAPE, "backspace": VK_BACK,
    "delete": VK_DELETE, "insert": VK_INSERT, "ins": VK_INSERT, "home": VK_HOME, "end": VK_END, "pageup": VK_PRIOR,
    "pagedown": VK_NEXT, "up": VK_UP, "down": VK_DOWN, "left": VK_LEFT,
    "right": VK_RIGHT, "space": VK_SPACE, "pause": VK_PAUSE,
    # Aliases models commonly use (xdotool / Playwright / OpenAI keypress names).
    "return": VK_RETURN, "escape": VK_ESCAPE, "del": VK_DELETE, "bksp": VK_BACK,
    "pgup": VK_PRIOR, "pgdn": VK_NEXT, "page_up": VK_PRIOR, "page_down": VK_NEXT,
    "arrowup": VK_UP, "arrowdown": VK_DOWN, "arrowleft": VK_LEFT, "arrowright": VK_RIGHT,
    "printscreen": 0x2C, "prtsc": 0x2C, "capslock": 0x14, "apps": 0x5D, "menu": 0x5D,
    "-": 0xBD, "=": 0xBB, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA, "'": 0xDE,
    "[": 0xDB, "]": 0xDD, "\\": 0xDC, "`": 0xC0,
}
_NAMED.update({f"f{i}": 0x70 + i - 1 for i in range(1, 25)})
_NAMED.update({str(d): ord(str(d)) for d in range(10)})
# Letters map to uppercase VK codes.
for _c in range(ord("a"), ord("z") + 1):
    _NAMED[chr(_c)] = _c - 32

_SEPARATORS = ("+", ",", " ")


def parse_keys(spec: str) -> list[int]:
    """Parse one chord such as 'ctrl+shift+s', 'win+r' or 'win,r' into VK codes, modifiers
    first. '+', ',' and spaces all join keys of the same chord. Raises ValueError with a
    usable example on unknown names."""
    raw = (spec or "").strip().lower()
    if not raw:
        raise ValueError('empty key spec; example: "ctrl+s"')
    names: list[str] = []
    buf = ""
    for ch in raw:
        if ch in _SEPARATORS and buf:
            names.append(buf)
            buf = ""
        elif ch in _SEPARATORS:
            if ch == "," and not names and not buf:
                buf = ch  # a lone "," key
            continue
        else:
            buf += ch
    if buf:
        names.append(buf)
    mods: list[int] = []
    rest: list[int] = []
    for n in names:
        if n in _MODIFIERS:
            vk = _MODIFIERS[n]
            if vk not in mods:
                mods.append(vk)
        elif n in _NAMED:
            rest.append(_NAMED[n])
        else:
            raise ValueError(f'unknown key name: {n!r}; examples: "ctrl+s", "win+r", "alt+f4", '
                             '"enter", "escape", "pagedown", "f5"')
    return mods + rest
