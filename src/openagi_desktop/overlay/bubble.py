"""Translucent narration bubble with clickable Stop/Resume and approval buttons."""
from __future__ import annotations

import math
import time
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ..capture import list_monitors
from ..config import Config
from .state import OverlayModel
from .winutil import make_overlay_window, set_physical_geometry

_BUBBLE_W = 360
_MARGIN = 18
_DODGE_DIST_PX = 120
_OPPOSITE = {
    "bottom-right": "top-left",
    "bottom-left": "top-right",
    "top-right": "bottom-left",
    "top-left": "bottom-right",
}


class _ControlsBar(QWidget):
    """Tiny clickable overlay holding only Stop/Resume and approval buttons."""

    def __init__(self, on_stop_resume: Callable[[], None],
                 on_approve: Callable[[str, str], None]) -> None:
        super().__init__()
        self._on_stop_resume = on_stop_resume
        self._on_approve = on_approve
        self._req_id: str | None = None
        self.affinity_ok = make_overlay_window(self, clickable=True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.stop_btn = QPushButton("Parar")
        self.stop_btn.setFixedHeight(28)
        self.stop_btn.setStyleSheet(
            "QPushButton { background: rgba(239,68,68,215); color: white; border: none;"
            " border-radius: 6px; padding: 0 10px; font: 600 11px 'Segoe UI'; }"
            "QPushButton:hover { background: rgba(220,38,38,240); }"
        )
        self.stop_btn.clicked.connect(self._on_stop_resume)

        self.btn_once = QPushButton("Permitir uma vez")
        self.btn_always = QPushButton("Sempre")
        self.btn_deny = QPushButton("Negar")
        for b, bg in (
            (self.btn_once, "rgba(34,197,94,215)"),
            (self.btn_always, "rgba(59,130,246,215)"),
            (self.btn_deny, "rgba(100,116,139,215)"),
        ):
            b.setFixedHeight(28)
            b.setStyleSheet(
                f"QPushButton {{ background: {bg}; color: white; border: none;"
                " border-radius: 6px; padding: 0 8px; font: 600 11px 'Segoe UI'; }"
            )
            b.hide()

        self.btn_once.clicked.connect(lambda: self._answer("once"))
        self.btn_always.clicked.connect(lambda: self._answer("always"))
        self.btn_deny.clicked.connect(lambda: self._answer("deny"))

        layout.addWidget(self.btn_once)
        layout.addWidget(self.btn_always)
        layout.addWidget(self.btn_deny)
        layout.addStretch(1)
        layout.addWidget(self.stop_btn)

    def _answer(self, choice: str) -> None:
        if self._req_id is not None:
            self._on_approve(self._req_id, choice)

    def sync(self, model: OverlayModel) -> None:
        # Only a real stop offers "Retomar": a takeover pause resumes by itself, and a
        # click during it means "stop" (the click is itself physical input).
        stopped = model.state == "stopped"
        self.stop_btn.setText("Retomar" if stopped else "Parar")
        self.stop_btn.setStyleSheet(
            f"QPushButton {{ background: {'rgba(34,197,94,215)' if stopped else 'rgba(239,68,68,215)'};"
            " color: white; border: none; border-radius: 6px; padding: 0 10px;"
            " font: 600 11px 'Segoe UI'; }"
        )
        has_app = model.pending_approval is not None
        self._req_id = model.pending_approval[0] if model.pending_approval else None
        for b in (self.btn_once, self.btn_always, self.btn_deny):
            b.setVisible(has_app)


class Bubble(QWidget):
    """Click-through translucent narration card + clickable companion control bar."""

    def __init__(self, cfg: Config, on_stop_resume: Callable[[], None],
                 on_approve: Callable[[str, str], None]) -> None:
        super().__init__()
        self._cfg = cfg
        self._model = OverlayModel()
        self._forced_color: QColor | None = None
        self._corner = cfg.bubble_corner
        self._last_rect = (0, 0, _BUBBLE_W, 140)
        self.affinity_ok = make_overlay_window(self, clickable=False)
        self.controls = _ControlsBar(on_stop_resume, on_approve)

    def _force_color(self, hex_color: str) -> None:
        self._forced_color = QColor(hex_color)
        self.update()

    def _compute_height(self) -> int:
        h = 42  # header
        if self._status_line(self._model):
            h += 20
        if self._model.why:
            h += 24
        if self._model.plan:
            h += 20
        if self._model.target_app:
            h += 18
        if self._model.capturing:
            h += 18
        h += len(self._model.trail) * 18
        if self._model.pending_approval is not None:
            h += 26
        h += 42  # bottom controls bar + padding
        return max(110, min(h, 360))

    @staticmethod
    def _status_line(m: OverlayModel) -> tuple[str, QColor] | None:
        if m.state == "stopped":
            return ("Parado. Clique em Retomar para continuar.", QColor(248, 113, 113))
        if m.state == "paused":
            return ("Pausado: você assumiu", QColor(253, 224, 71))
        if m.notice:
            return (f"Bloqueado: {m.notice}", QColor(248, 113, 113))
        return None

    def _corner_rect(self, corner: str, w: int, h: int) -> tuple[int, int, int, int]:
        monitors = list_monitors()
        wl, wt, wr, wb = (monitors[0].work_rect or monitors[0].rect) if monitors else (0, 0, 1920, 1032)
        left = wl + _MARGIN if "left" in corner else max(wl + _MARGIN, wr - w - _MARGIN)
        top = wt + _MARGIN if "top" in corner else max(wt + _MARGIN, wb - h - _MARGIN)
        return (left, top, left + w, top + h)

    def update_state(self, model: OverlayModel, ghost_pos: tuple[int, int] | None = None,
                     now: float | None = None) -> None:
        self._model = model
        self.controls.sync(model)
        t = time.time() if now is None else now
        if not model.visible(t):
            self.hide()
            self.controls.hide()
            return

        h = self._compute_height()
        corner = self._cfg.bubble_corner
        if model.dodge_until > t:  # our controls were over the agent's target
            corner = _OPPOSITE.get(corner, "top-left")
        rect = self._corner_rect(corner, _BUBBLE_W, h)
        if ghost_pos is not None:
            gx, gy = ghost_pos
            # Distance from ghost cursor to bubble rect
            dx = max(rect[0] - gx, 0, gx - rect[2])
            dy = max(rect[1] - gy, 0, gy - rect[3])
            if math.hypot(dx, dy) < _DODGE_DIST_PX:
                corner = _OPPOSITE.get(corner, "top-left")
                rect = self._corner_rect(corner, _BUBBLE_W, h)

        self._corner = corner
        self._last_rect = rect
        set_physical_geometry(self, *rect)
        if not self.isVisible():
            self.show()
            set_physical_geometry(self, *rect)

        bar_l = rect[0] + 12
        bar_r = rect[2] - 12
        bar_b = rect[3] - 10
        bar_t = bar_b - 30
        set_physical_geometry(self.controls, bar_l, bar_t, bar_r, bar_b)
        if not self.controls.isVisible():
            self.controls.show()
            set_physical_geometry(self.controls, bar_l, bar_t, bar_r, bar_b)
        self.update()

    def closeEvent(self, ev) -> None:
        self.controls.close()
        super().closeEvent(ev)

    def hideEvent(self, ev) -> None:
        self.controls.hide()
        super().hideEvent(ev)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._forced_color is not None:
            p.fillRect(self.rect(), self._forced_color)
            return

        alpha = max(80, min(245, int(self._cfg.bubble_opacity * 255)))
        r = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, QColor(18, 22, 32, alpha))
        p.setPen(QPen(QColor(148, 163, 184, 90), 1.0))
        p.drawPath(path)

        m = self._model
        x = 14
        y = 22
        max_w = self.width() - 28

        # Header: client · state · elapsed
        elapsed = ""
        if m.started_at is not None:
            secs = max(0, int(time.time() - m.started_at))
            elapsed = f" · {secs}s"
        header = f"{m.client or 'desktop'} · {m.state}{elapsed}"
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor(148, 163, 184))
        p.drawText(x, y, max_w, 18, Qt.AlignmentFlag.AlignLeft, header)
        y += 20

        status = self._status_line(m)
        if status is not None:
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.setPen(status[1])
            p.drawText(x, y, max_w, 18, Qt.AlignmentFlag.AlignLeft, status[0])
            y += 20

        if m.why:
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            p.setPen(QColor(248, 250, 252))
            p.drawText(x, y, max_w, 22, Qt.AlignmentFlag.AlignLeft, m.why)
            y += 22

        if m.plan:
            p.setFont(QFont("Segoe UI", 9))
            p.setPen(QColor(186, 230, 253))
            p.drawText(x, y, max_w, 18, Qt.AlignmentFlag.AlignLeft, f"[{m.step}] {m.plan}")
            y += 18

        if m.target_app:
            p.setFont(QFont("Segoe UI", 8))
            p.setPen(QColor(148, 163, 184))
            p.drawText(x, y, max_w, 16, Qt.AlignmentFlag.AlignLeft, f"app: {m.target_app}")
            y += 16

        if m.capturing:
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            p.setPen(QColor(56, 189, 248))
            p.drawText(x, y, max_w, 16, Qt.AlignmentFlag.AlignLeft, "capturando a tela...")
            y += 16

        p.setFont(QFont("Segoe UI", 8))
        for summary, ok in m.trail:
            p.setPen(QColor(74, 222, 128) if ok else QColor(248, 113, 113))
            mark = "✓" if ok else "✗"
            p.drawText(x, y, max_w, 16, Qt.AlignmentFlag.AlignLeft, f"{mark} {summary}")
            y += 16

        if m.pending_approval is not None:
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            p.setPen(QColor(253, 224, 71))
            p.drawText(x, y + 4, max_w, 20, Qt.AlignmentFlag.AlignLeft,
                       f"Permitir que o agente use o {m.pending_approval[1]}?")
