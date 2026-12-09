"""Per-monitor animated gradient border around each monitor's work area."""
from __future__ import annotations

import math

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from ..capture import Rect, list_monitors
from .winutil import geometry_physical, make_overlay_window, set_physical_geometry


class _EdgeWindow(QWidget):
    def __init__(self, rect: Rect, horizontal: bool) -> None:
        super().__init__()
        self._rect = rect
        self._horizontal = horizontal
        self._phase = 0.0
        self._active = True
        self._forced_color: QColor | None = None
        self.affinity_ok = make_overlay_window(self, clickable=False)
        set_physical_geometry(self, *rect)

    def geometry_physical(self) -> Rect:
        return geometry_physical(self)

    def set_phase(self, phase: float, active: bool) -> None:
        self._phase = phase
        self._active = active
        self.update()

    def set_forced_color(self, color: QColor | None) -> None:
        self._forced_color = color
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if self._forced_color is not None:
            p.fillRect(self.rect(), self._forced_color)
            return
        w, h = self.width(), self.height()
        grad = QLinearGradient(0, 0, w if self._horizontal else 0, 0 if self._horizontal else h)
        # Soft animated cyan -> violet -> teal gradient with alpha <= 0.55 (140/255)
        alpha = 135 if self._active else 55
        s = 0.5 + 0.5 * math.sin(self._phase * 2.0 * math.pi)
        c1 = QColor(56, 189, 248, alpha)
        c2 = QColor(168, 85, 247, alpha)
        c3 = QColor(45, 212, 191, alpha)
        grad.setColorAt(0.0, c1 if s < 0.5 else c3)
        grad.setColorAt(0.5, c2)
        grad.setColorAt(1.0, c3 if s < 0.5 else c1)
        p.fillRect(self.rect(), grad)


class BorderSet:
    """4 thin (6 px) edge windows per monitor along MONITORINFO.rcWork."""

    def __init__(self, thickness: int = 6) -> None:
        self.thickness = thickness
        self.windows: list[_EdgeWindow] = []
        self._active = True
        self._phase = 0.0
        for m in list_monitors():
            wl, wt, wr, wb = m.work_rect or m.rect
            t = min(thickness, max(1, (wr - wl) // 4), max(1, (wb - wt) // 4))
            edges = (
                ((wl, wt, wr, wt + t), True),
                ((wl, wb - t, wr, wb), True),
                ((wl, wt + t, wl + t, wb - t), False),
                ((wr - t, wt + t, wr, wb - t), False),
            )
            for rect, horiz in edges:
                self.windows.append(_EdgeWindow(rect, horiz))
        self._timer = QTimer()
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.033 / 2.5) % 1.0
        for w in self.windows:
            w.set_phase(self._phase, self._active)

    def show(self) -> None:
        for w in self.windows:
            set_physical_geometry(w, *w._rect)
            w.show()
            set_physical_geometry(w, *w._rect)
        if self._active and not self._timer.isActive():
            self._timer.start()

    def hide(self) -> None:
        self._timer.stop()
        for w in self.windows:
            w.hide()

    def close(self) -> None:
        self._timer.stop()
        for w in self.windows:
            w.close()

    def set_active(self, active: bool) -> None:
        self._active = active
        if active and any(w.isVisible() for w in self.windows):
            if not self._timer.isActive():
                self._timer.start()
        elif not active:
            self._timer.stop()
        for w in self.windows:
            w.set_phase(self._phase, active)

    def _force_color(self, hex_color: str) -> None:
        c = QColor(hex_color)
        for w in self.windows:
            w.set_forced_color(c)
