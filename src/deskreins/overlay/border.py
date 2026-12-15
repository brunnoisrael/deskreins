"""Glowing border around each monitor's work area while the agent is in control.

Colours flow continuously along the whole perimeter (they meet seamlessly at the corners),
the glow fades from the screen edge inward, and every change (fade in/out, state tint,
intensity) glides: nothing blinks. The windows are click-through and excluded from screen
capture, so they never need to hide for the agent's screenshots.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from ..capture import Rect, list_monitors
from .style import RGB, flow_rgb, mix, qcolor
from .winutil import geometry_physical, make_overlay_window, set_physical_geometry

_CORE_PX = 2.0  # fully opaque line right at the screen edge
_STOPS_PER_PERIMETER = 48  # gradient stops sampled along the perimeter


def _falloff(d: float, thickness: float) -> float:
    """Glow alpha (0..1) at distance d (physical px) from the screen edge."""
    if d < _CORE_PX:
        return 1.0
    x = (d - _CORE_PX) / max(1.0, thickness - _CORE_PX)
    return max(0.0, 1.0 - x) ** 2.2


def _mask(edge: str, w: int, h: int, t: int) -> QImage:
    """Premultiplied black+alpha mask: distance to the nearest outer screen edge. The
    horizontal bands own the corners, where the distance is min(x, y): one smooth glow."""
    lut = bytes(round(255 * _falloff(d, t)) for d in range(max(w, h) + 1))

    def px(a: int) -> bytes:
        return bytes((0, 0, 0, a))

    rows: list[bytes] = []
    if edge in ("top", "bottom"):
        for y in range(h):
            dy = y if edge == "top" else h - 1 - y
            row = bytearray(px(lut[dy]) * w)
            for x in range(min(t, w)):
                a = px(lut[min(x, dy)])
                row[x * 4:x * 4 + 4] = a
                xr = w - 1 - x
                row[xr * 4:xr * 4 + 4] = a
            rows.append(bytes(row))
    else:
        row = b"".join(px(lut[x if edge == "left" else w - 1 - x]) for x in range(w))
        rows = [row] * h
    data = b"".join(rows)
    img = QImage(data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)
    return img.copy()  # own the pixels (data is a temporary)


class _EdgeWindow(QWidget):
    def __init__(self, rect: Rect, edge: str, mon: Rect, thickness: int) -> None:
        super().__init__()
        self._rect = rect
        self._edge = edge
        self._mon = mon
        self._t = thickness
        self._mask: QImage | None = None
        self._phase = 0.0
        self._presence = 0.0
        self._intensity = 1.0
        self._tone: RGB = (0, 0, 0)
        self._tone_mix = 0.0
        self._forced_color: QColor | None = None
        self.affinity_ok = make_overlay_window(self, clickable=False)
        set_physical_geometry(self, *rect)

    def geometry_physical(self) -> Rect:
        return geometry_physical(self)

    def set_visual(self, phase: float, presence: float, intensity: float, tone: RGB,
                   tone_mix: float) -> None:
        self._phase, self._presence, self._intensity = phase, presence, intensity
        self._tone, self._tone_mix = tone, tone_mix
        self.update()

    def set_forced_color(self, color: QColor | None) -> None:
        self._forced_color = color
        self.update()

    def _perimeter_pos(self, frac: float) -> float:
        """Clockwise perimeter position (0..1) of the point at `frac` along this window's
        long side, so colours meet seamlessly at the corners."""
        ml, mt, mr, mb = self._mon
        W, H = mr - ml, mb - mt
        P = 2.0 * (W + H)
        l, t, r, b = self._rect
        if self._edge == "top":
            pos = (l - ml) + frac * (r - l)
        elif self._edge == "right":
            pos = W + (t - mt) + frac * (b - t)
        elif self._edge == "bottom":  # runs right -> left
            pos = W + H + (mr - r) + frac * (r - l)
        else:  # left runs bottom -> top
            pos = 2 * W + H + (mb - b) + frac * (b - t)
        return pos / P

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        if self._forced_color is not None:
            p.fillRect(self.rect(), self._forced_color)
            return
        if self._presence <= 0.003:
            return
        w, h = self.width(), self.height()
        horizontal = self._edge in ("top", "bottom")
        reverse = self._edge in ("bottom", "left")  # perimeter runs against the axis
        grad = QLinearGradient(0, 0, w if horizontal else 0, 0 if horizontal else h)
        ml, mt, mr, mb = self._mon
        span = (self._rect[2] - self._rect[0]) if horizontal else (self._rect[3] - self._rect[1])
        n = max(2, math.ceil(_STOPS_PER_PERIMETER * span / (2.0 * ((mr - ml) + (mb - mt)))))
        alpha = 255.0 * self._presence * self._intensity
        for i in range(n + 1):
            frac = i / n
            u = self._perimeter_pos(1.0 - frac if reverse else frac) - self._phase
            rgb = mix(flow_rgb(u), self._tone, self._tone_mix)
            grad.setColorAt(frac, qcolor(rgb, alpha))
        p.fillRect(self.rect(), grad)

        pw, ph = self._rect[2] - self._rect[0], self._rect[3] - self._rect[1]
        if self._mask is None or self._mask.size().width() != pw or self._mask.size().height() != ph:
            self._mask = _mask(self._edge, pw, ph, self._t)
            self._mask.setDevicePixelRatio(self.devicePixelRatioF() or 1.0)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(QPointF(0, 0), self._mask)


class BorderSet:
    """Four edge windows per monitor along MONITORINFO.rcWork (never over the taskbar).
    The overlay controller drives it each frame through `set_visual`."""

    def __init__(self, thickness: int = 12) -> None:
        self.thickness = thickness
        self.windows: list[_EdgeWindow] = []
        for m in list_monitors():
            mon = m.work_rect or m.rect
            wl, wt, wr, wb = mon
            t = max(4, round(thickness * (m.scale or 1.0)))
            t = min(t, max(1, (wr - wl) // 4), max(1, (wb - wt) // 4))
            edges = (
                ((wl, wt, wr, wt + t), "top"),
                ((wl, wb - t, wr, wb), "bottom"),
                ((wl, wt + t, wl + t, wb - t), "left"),
                ((wr - t, wt + t, wr, wb - t), "right"),
            )
            for rect, edge in edges:
                self.windows.append(_EdgeWindow(rect, edge, mon, t))
        self._shown = False

    def show(self) -> None:
        if self._shown and all(w.isVisible() for w in self.windows):
            return
        for w in self.windows:
            set_physical_geometry(w, *w._rect)
            w.show()
            set_physical_geometry(w, *w._rect)
        self._shown = True

    def hide(self) -> None:
        if not self._shown:
            return
        for w in self.windows:
            w.hide()
        self._shown = False

    def close(self) -> None:
        for w in self.windows:
            w.close()
        self._shown = False

    def set_visual(self, phase: float, presence: float, intensity: float, tone: RGB,
                   tone_mix: float) -> None:
        for w in self.windows:
            w.set_visual(phase, presence, intensity, tone, tone_mix)

    def _force_color(self, hex_color: str) -> None:
        c = QColor(hex_color)
        for w in self.windows:
            w.set_forced_color(c)
