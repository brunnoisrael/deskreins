"""The agent's own cursor: glides to each target and ripples on clicks."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .style import CYAN, RED, VIOLET, qcolor
from .winutil import make_overlay_window, set_physical_geometry

_CANVAS = 84  # logical px canvas centred on the cursor point
_RING_S = 0.55


def _dpr() -> float:
    scr = QApplication.primaryScreen()
    return float(scr.devicePixelRatio()) if scr is not None else 1.0


class Ghost(QWidget):
    """Non-activating, click-through, capture-excluded agent cursor."""

    def __init__(self) -> None:
        super().__init__()
        self._cx = self._cy = 0.0
        self._sx = self._sy = 0.0
        self._tx = self._ty = 0.0
        self._move_t0: float | None = None
        self._move_s = 0.25
        self._ring_t0: float | None = None
        self._ring_ok = True
        self._presence = 1.0
        self._forced_color: QColor | None = None
        self._last_geo: tuple[int, int, int, int] | None = None
        self.affinity_ok = make_overlay_window(self, clickable=False)

    def center_physical(self) -> tuple[int, int]:
        return (round(self._cx), round(self._cy))

    def move_to(self, px: int, py: int) -> None:
        if not self.isVisible():
            self._cx = self._tx = float(px)
            self._cy = self._ty = float(py)
            self._move_t0 = None
            self._reposition()
            self.show()
            self._reposition()
            return
        self._sx, self._sy = self._cx, self._cy
        self._tx, self._ty = float(px), float(py)
        dist = math.hypot(self._tx - self._sx, self._ty - self._sy)
        self._move_s = 0.18 + min(0.32, dist / 2400.0)  # longer trips take a bit longer
        self._move_t0 = time.monotonic()

    def trigger_click(self, ok: bool = True) -> None:
        self._ring_t0 = time.monotonic()
        self._ring_ok = ok
        self.update()

    def set_presence(self, presence: float) -> None:
        if abs(presence - self._presence) > 0.002:
            self._presence = presence
            self.update()

    def animating(self) -> bool:
        return self._move_t0 is not None or self._ring_t0 is not None

    def _reposition(self) -> None:
        half = round(_CANVAS * _dpr() / 2)
        x, y = round(self._cx) - half, round(self._cy) - half
        geo = (x, y, x + 2 * half, y + 2 * half)
        if geo != self._last_geo:
            self._last_geo = geo
            set_physical_geometry(self, *geo)

    def tick(self) -> None:
        """Advance the glide and the click ripple; called by the overlay's frame timer."""
        now = time.monotonic()
        if self._move_t0 is not None:
            t = min(1.0, (now - self._move_t0) / self._move_s)
            ease = 1.0 - (1.0 - t) ** 3  # ease-out cubic
            self._cx = self._sx + (self._tx - self._sx) * ease
            self._cy = self._sy + (self._ty - self._sy) * ease
            self._reposition()
            if t >= 1.0:
                self._move_t0 = None
        if self._ring_t0 is not None and now - self._ring_t0 >= _RING_S:
            self._ring_t0 = None
        if self.animating():
            self.update()

    def _force_color(self, hex_color: str) -> None:
        self._forced_color = QColor(hex_color)
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._forced_color is not None:
            p.fillRect(self.rect(), self._forced_color)
            return
        if self._presence <= 0.003:
            return
        p.setOpacity(self._presence)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._ring_t0 is not None:  # two staggered ripples
            col = CYAN if self._ring_ok else RED
            for delay in (0.0, 0.12):
                prog = (time.monotonic() - self._ring_t0 - delay) / (_RING_S - 0.12)
                if 0.0 <= prog <= 1.0:
                    e = 1.0 - (1.0 - prog) ** 2
                    p.setPen(QPen(qcolor(col, 210 * (1.0 - prog)), 2.2))
                    p.setBrush(qcolor(col, 40 * (1.0 - prog)) if delay == 0 else Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QPointF(cx, cy), 5.0 + e * 22.0, 5.0 + e * 22.0)

        path = QPainterPath()  # pointer arrow, tip at the exact point
        pts = ((0, 0), (0, 19), (4.8, 14.8), (8.6, 22.6), (11.8, 21.2), (8.1, 13.6), (14.2, 13.6))
        path.moveTo(cx + pts[0][0], cy + pts[0][1])
        for x, y in pts[1:]:
            path.lineTo(cx + x, cy + y)
        path.closeSubpath()

        p.setPen(Qt.PenStyle.NoPen)  # soft shadow
        for i, a in ((3.0, 22), (2.0, 34), (1.0, 46)):
            p.setBrush(QColor(0, 0, 0, a))
            p.drawPath(path.translated(i * 0.5, i))

        g = QLinearGradient(cx, cy, cx + 12, cy + 22)
        g.setColorAt(0.0, qcolor(CYAN, 255))
        g.setColorAt(1.0, qcolor(VIOLET, 255))
        p.setBrush(g)
        p.setPen(QPen(QColor(255, 255, 255, 245), 1.6, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
