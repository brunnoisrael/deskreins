"""Ghost cursor and click ring overlay."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .winutil import make_overlay_window, set_physical_geometry

_CANVAS = 64  # physical px canvas centered on cursor point
_CURSOR_SIZE = 28
_MOVE_DURATION_S = 0.150
_RING_DURATION_S = 0.350


class Ghost(QWidget):
    """28 px non-activating, click-through, capture-excluded agent cursor."""

    def __init__(self) -> None:
        super().__init__()
        self._cx = 0.0
        self._cy = 0.0
        self._start_x = 0.0
        self._start_y = 0.0
        self._target_x = 0.0
        self._target_y = 0.0
        self._move_t0: float | None = None
        self._ring_t0: float | None = None
        self._ring_ok = True
        self._forced_color: QColor | None = None
        self.affinity_ok = make_overlay_window(self, clickable=False)
        self._timer = QTimer()
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def center_physical(self) -> tuple[int, int]:
        return (round(self._cx), round(self._cy))

    def move_to(self, px: int, py: int) -> None:
        now = time.monotonic()
        if not self.isVisible():
            self._cx = self._target_x = float(px)
            self._cy = self._target_y = float(py)
            self._move_t0 = None
            self.show()
            self._reposition()
        else:
            self._start_x, self._start_y = self._cx, self._cy
            self._target_x, self._target_y = float(px), float(py)
            self._move_t0 = now
            if not self._timer.isActive():
                self._timer.start()

    def trigger_click(self, ok: bool = True) -> None:
        self._ring_t0 = time.monotonic()
        self._ring_ok = ok
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def _reposition(self) -> None:
        half = _CANVAS // 2
        x = round(self._cx) - half
        y = round(self._cy) - half
        set_physical_geometry(self, x, y, x + _CANVAS, y + _CANVAS)

    def _tick(self) -> None:
        now = time.monotonic()
        active = False
        if self._move_t0 is not None:
            t = min(1.0, (now - self._move_t0) / _MOVE_DURATION_S)
            ease = 1.0 - (1.0 - t) ** 2
            self._cx = self._start_x + (self._target_x - self._start_x) * ease
            self._cy = self._start_y + (self._target_y - self._start_y) * ease
            self._reposition()
            if t >= 1.0:
                self._move_t0 = None
            else:
                active = True
        if self._ring_t0 is not None:
            if (now - self._ring_t0) >= _RING_DURATION_S:
                self._ring_t0 = None
            else:
                active = True
        if not active:
            self._timer.stop()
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
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0

        # Click ring
        if self._ring_t0 is not None:
            prog = min(1.0, (time.monotonic() - self._ring_t0) / _RING_DURATION_S)
            radius = 8.0 + prog * 18.0
            alpha = int((1.0 - prog) * 200)
            col = QColor(56, 189, 248, alpha) if self._ring_ok else QColor(248, 113, 113, alpha)
            p.setPen(QPen(col, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), radius, radius)

        # 28 px pointer arrow anchored near center
        scale = _CURSOR_SIZE / 28.0
        path = QPainterPath()
        path.moveTo(cx, cy)
        path.lineTo(cx, cy + 20 * scale)
        path.lineTo(cx + 5.5 * scale, cy + 15.5 * scale)
        path.lineTo(cx + 10.5 * scale, cy + 24 * scale)
        path.lineTo(cx + 13.5 * scale, cy + 22.5 * scale)
        path.lineTo(cx + 8.5 * scale, cy + 14 * scale)
        path.lineTo(cx + 15 * scale, cy + 14 * scale)
        path.closeSubpath()

        p.setPen(QPen(QColor(15, 23, 42, 230), 2.0))
        p.setBrush(QColor(56, 189, 248, 235))
        p.drawPath(path)

        # Subtle dot on the tip
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 230))
        p.drawEllipse(QRectF(cx - 2, cy - 2, 4, 4))
