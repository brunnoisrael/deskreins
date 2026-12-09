"""Key spec parsing ("ctrl+shift+s" -> VK codes) and forbidden-combo policy."""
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

_MODIFIERS = {"ctrl": VK_CONTROL, "alt": VK_MENU, "shift": VK_SHIFT}
_NAMED = {
    "enter": VK_RETURN, "tab": VK_TAB, "esc": VK_ESCAPE, "backspace": VK_BACK,
    "delete": VK_DELETE, "insert": VK_INSERT, "ins": VK_INSERT, "home": VK_HOME, "end": VK_END, "pageup": VK_PRIOR,
    "pagedown": VK_NEXT, "up": VK_UP, "down": VK_DOWN, "left": VK_LEFT,
    "right": VK_RIGHT, "space": VK_SPACE, "pause": VK_PAUSE,
    # Recognized so that forbidden combos can be detected.
    "win": VK_LWIN, "lwin": VK_LWIN, "rwin": VK_RWIN, "meta": VK_LWIN, "super": VK_LWIN,
}
_NAMED.update({f"f{i}": 0x70 + i - 1 for i in range(1, 25)})
_NAMED.update({str(d): ord(str(d)) for d in range(10)})
# Letters map to uppercase VK codes.
for _c in range(ord("a"), ord("z") + 1):
    _NAMED[chr(_c)] = _c - 32

FORBIDDEN_COMBOS: frozenset[frozenset[int]] = frozenset(
    {frozenset({VK_CONTROL, VK_ESCAPE})}
)
_WIN_KEYS = frozenset({VK_LWIN, VK_RWIN})


def parse_keys(spec: str) -> list[int]:
    """Parse 'ctrl+shift+s' into VK codes, modifiers first. Raises ValueError on unknown names."""
    names = [n.strip().lower() for n in spec.split("+")]
    if not spec.strip() or any(not n for n in names):
        raise ValueError(f"empty key name in {spec!r}")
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
            raise ValueError(f"unknown key name: {n!r}")
    return mods + rest


def is_forbidden(vks: list[int]) -> bool:
    s = frozenset(vks)
    if s & _WIN_KEYS:
        return True
    return any(combo <= s for combo in FORBIDDEN_COMBOS)
