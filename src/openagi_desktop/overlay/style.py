"""Shared look of the overlay: palette, fonts and smooth-motion helpers.

Everything animates continuously (no on/off jumps): values glide toward their targets with
`approach`, and the border's colours flow along a cyclic palette.
"""
from __future__ import annotations

import math

from PySide6.QtGui import QColor, QFont

RGB = tuple[float, float, float]

# Flowing border palette (cyclic): sky, indigo, violet, teal.
FLOW: tuple[RGB, ...] = ((56, 189, 248), (129, 140, 248), (192, 132, 252), (45, 212, 191))

AMBER: RGB = (251, 191, 36)
RED: RGB = (248, 113, 113)
ORANGE: RGB = (251, 146, 60)
CYAN: RGB = (56, 189, 248)
VIOLET: RGB = (167, 139, 250)
GREEN: RGB = (74, 222, 128)

TEXT = QColor(241, 245, 249)
MUTED = QColor(148, 163, 184)
FAINT = QColor(100, 116, 139)

# activity -> (tone colour or None for the flowing palette, border intensity 0..1)
LOOK: dict[str, tuple[RGB | None, float]] = {
    "acting": (None, 1.0),
    "observing": (None, 1.0),
    "thinking": (None, 0.6),
    "approval": (AMBER, 1.0),
    "paused": (AMBER, 0.85),
    "stopped": (RED, 0.9),
    "refused": (ORANGE, 0.95),
}

TITLES = {
    "approval": "Precisa da sua confirmação",
    "paused": "Pausado: você assumiu o controle",
    "stopped": "Parado por você",
}
DEFAULT_TITLE = "IA controlando este computador"

SUBTITLES = {
    "acting": "agindo",
    "observing": "olhando a tela",
    "thinking": "pensando no próximo passo",
    "approval": "aguardando sua resposta",
    "paused": "continua sozinho quando você parar de usar",
    "stopped": "clique em Retomar para continuar",
    "refused": "uma ação foi recusada",
}


def approach(cur: float, target: float, dt: float, tau: float) -> float:
    """Exponential glide from cur to target; tau is the time constant in seconds."""
    if tau <= 0:
        return target
    return cur + (target - cur) * (1.0 - math.exp(-dt / tau))


def approach_rgb(cur: RGB, target: RGB, dt: float, tau: float) -> RGB:
    return (approach(cur[0], target[0], dt, tau), approach(cur[1], target[1], dt, tau),
            approach(cur[2], target[2], dt, tau))


def mix(a: RGB, b: RGB, t: float) -> RGB:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def flow_rgb(u: float) -> RGB:
    """Colour at position u (any real, period 1) of the cyclic palette, smoothly blended."""
    n = len(FLOW)
    x = (u % 1.0) * n
    i = int(x) % n
    f = x - int(x)
    f = f * f * (3.0 - 2.0 * f)  # smoothstep: no visible bands between stops
    return mix(FLOW[i], FLOW[(i + 1) % n], f)


def qcolor(rgb: RGB, alpha: float) -> QColor:
    a = max(0, min(255, round(alpha)))
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), a)


def font(px: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setFamilies(["Segoe UI Variable Text", "Segoe UI"])
    f.setPixelSize(max(1, round(px)))
    f.setWeight(weight)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f
