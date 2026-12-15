"""The "AI is in control" card: what the agent is doing and why, its last steps, and the
Stop/Resume and approval buttons.

The card itself is click-through; only the small button bar (`_ControlsBar`) takes clicks.
Layout has fixed slots, so the card does not jump in size at every step; moves between
corners cross-fade, and a dodge holds for a while instead of bouncing back and forth.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from ..capture import list_monitors
from ..config import Config
from ..i18n import t
from .state import OverlayModel
from .style import (
    AMBER,
    CYAN,
    FAINT,
    GREEN,
    LOOK,
    MUTED,
    ORANGE,
    RED,
    RGB,
    TEXT,
    VIOLET,
    flow_rgb,
    font,
    mix,
    qcolor,
    subtitle_for,
    title_for,
)
from .winutil import make_overlay_window, set_physical_geometry

# Logical px (multiplied by the monitor scale for physical geometry).
_CARD_W = 352
_SHADOW = 16  # transparent margin around the card for its soft shadow
_PAD = 16
_EDGE_GAP = 22  # card distance from the work-area edge (clear of the border glow)
_HEADER_H = 44
_WHY_LINE = 20
_PLAN_H = 18
_TRAIL_ROWS = 3
_TRAIL_ROW = 19
_FOOTER_H = 46
_BTN_H = 28
_DODGE_DIST = 140
_DODGE_HOLD_S = 8.0
_OPPOSITE = {
    "bottom-right": "top-left",
    "bottom-left": "top-right",
    "top-right": "bottom-left",
    "top-left": "bottom-right",
}


def _wrap(fm: QFontMetricsF, text: str, width: float, max_lines: int) -> list[str]:
    """Word-wrap into at most max_lines lines; the last one is elided if text is left."""
    words = text.split()
    lines: list[str] = []
    cur = ""
    i = 0
    while i < len(words):
        cand = f"{cur} {words[i]}" if cur else words[i]
        if not cur or fm.horizontalAdvance(cand) <= width:
            cur = cand
            i += 1
            continue
        if len(lines) == max_lines - 1:
            rest = " ".join([cur, *words[i:]])
            lines.append(fm.elidedText(rest, Qt.TextElideMode.ElideRight, width))
            return lines
        lines.append(fm.elidedText(cur, Qt.TextElideMode.ElideRight, width))
        cur = ""
    if cur:
        lines.append(fm.elidedText(cur, Qt.TextElideMode.ElideRight, width))
    return lines[:max_lines]


def _primary_monitor():
    mons = list_monitors()
    if not mons:
        return None
    return next((m for m in mons if m.primary), mons[0])


@dataclass
class _Button:
    label: str
    kind: str  # stop|resume|primary|secondary|neutral
    action: Callable[[], None]
    rect: QRectF = field(default_factory=QRectF)


class _ControlsBar(QWidget):
    """The only clickable part of the overlay: custom-painted pill buttons."""

    def __init__(self, on_stop_resume: Callable[[], None],
                 on_approve: Callable[[str, str], None]) -> None:
        super().__init__()
        self._on_stop_resume = on_stop_resume
        self._on_approve = on_approve
        self._req_id: str | None = None
        self._buttons: list[_Button] = []
        self._hover: int | None = None
        self._presence = 1.0
        self._sig: tuple = ()
        self.affinity_ok = make_overlay_window(self, clickable=True)
        self.setMouseTracking(True)

    def _answer(self, choice: str) -> None:
        if self._req_id is not None:
            self._on_approve(self._req_id, choice)

    def sync(self, model: OverlayModel) -> float:
        """Rebuild the buttons for the model; returns the bar's logical width."""
        # Only a real stop offers "Retomar": a takeover pause resumes by itself, and a
        # click during it means "stop" (the click is itself physical input).
        stopped = model.state == "stopped"
        self._req_id = model.pending_approval[0] if model.pending_approval else None
        allow_always = model.approval_meta.allow_always if model.approval_meta else True
        sig = (stopped, self._req_id, allow_always)
        if sig != self._sig:
            self._sig = sig
            btns: list[_Button] = []
            if self._req_id is not None:
                btns.append(_Button(t("btn.allow"), "primary", lambda: self._answer("once")))
                if allow_always:
                    btns.append(_Button(t("btn.always"), "secondary", lambda: self._answer("always")))
                btns.append(_Button(t("btn.deny"), "neutral", lambda: self._answer("deny")))
            btns.append(_Button(t("btn.resume") if stopped else t("btn.stop"),
                                "resume" if stopped else "stop", self._on_stop_resume))
            fm = QFontMetricsF(font(12.5, QFont.Weight.DemiBold))
            x = 1.0
            for b in btns:
                icon = 14.0 if b.kind in ("stop", "resume") else 0.0
                w = fm.horizontalAdvance(b.label) + 26.0 + icon
                b.rect = QRectF(x, 1.0, w, _BTN_H)
                x += w + 6.0
            self._buttons = btns
            self._hover = None
            self.update()
        return (self._buttons[-1].rect.right() + 1.0) if self._buttons else 0.0

    @property
    def labels(self) -> list[str]:
        return [b.label for b in self._buttons]

    def set_presence(self, presence: float) -> None:
        if abs(presence - self._presence) > 0.002:
            self._presence = presence
            self.update()

    def _hit(self, pos: QPointF) -> int | None:
        for i, b in enumerate(self._buttons):
            if b.rect.contains(pos):
                return i
        return None

    def mouseMoveEvent(self, ev) -> None:
        h = self._hit(ev.position())
        if h != self._hover:
            self._hover = h
            self.setCursor(Qt.CursorShape.PointingHandCursor if h is not None
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _ev) -> None:
        if self._hover is not None:
            self._hover = None
            self.update()

    def mousePressEvent(self, ev) -> None:
        h = self._hit(ev.position())
        if h is not None:
            self._buttons[h].action()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(self._presence)
        p.setFont(font(12.5, QFont.Weight.DemiBold))
        for i, b in enumerate(self._buttons):
            hov = i == self._hover
            r = b.rect.adjusted(0.5, 0.5, -0.5, -0.5)
            if b.kind == "primary":
                bg, border, fg = QColor(34, 197, 94, 255 if hov else 225), None, QColor(5, 46, 22)
            elif b.kind == "secondary":
                bg = QColor(59, 130, 246, 110 if hov else 70)
                border, fg = QColor(96, 165, 250, 170), QColor(219, 234, 254)
            elif b.kind == "neutral":
                bg = QColor(255, 255, 255, 34 if hov else 18)
                border, fg = QColor(255, 255, 255, 50), TEXT
            else:
                col = GREEN if b.kind == "resume" else RED
                bg = qcolor(col, 85 if hov else 48)
                border = qcolor(col, 170)
                fg = QColor(220, 252, 231) if b.kind == "resume" else QColor(254, 226, 226)
            p.setPen(QPen(border, 1.0) if border is not None else Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r, _BTN_H / 2, _BTN_H / 2)
            tx = r.left() + 13.0
            if b.kind in ("stop", "resume"):
                cy = r.center().y()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(fg)
                if b.kind == "stop":
                    p.drawRoundedRect(QRectF(tx, cy - 4.5, 9, 9), 2, 2)
                else:
                    tri = QPainterPath()
                    tri.moveTo(tx + 1, cy - 5)
                    tri.lineTo(tx + 10, cy)
                    tri.lineTo(tx + 1, cy + 5)
                    tri.closeSubpath()
                    p.drawPath(tri)
                tx += 14.0
            p.setPen(fg)
            p.drawText(QRectF(tx, r.top(), r.right() - tx - 12.0, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, b.label)


class Bubble(QWidget):
    """Click-through card plus its clickable companion button bar."""

    def __init__(self, cfg: Config, on_stop_resume: Callable[[], None],
                 on_approve: Callable[[str, str], None]) -> None:
        super().__init__()
        self._cfg = cfg
        self._model = OverlayModel()
        self._forced_color: QColor | None = None
        self._corner = cfg.bubble_corner
        self._pending_corner: str | None = None
        self._dodge_hold_until = 0.0
        self._swap = 1.0  # cross-fade level while moving to another corner
        self._presence = 1.0
        self._geo: tuple[int, int, int, int] | None = None
        self._bar_geo: tuple[int, int, int, int] | None = None
        self._last_rect = (0, 0, _CARD_W, 200)
        self._phase = 0.0
        self._tone: RGB = CYAN
        self._tone_mix = 0.0
        self._activity = "thinking"
        self._now = time.time()
        self.affinity_ok = make_overlay_window(self, clickable=False)
        self.controls = _ControlsBar(on_stop_resume, on_approve)

    def _force_color(self, hex_color: str) -> None:
        self._forced_color = QColor(hex_color)
        self.update()

    # ---- layout -------------------------------------------------------------------
    def _extra_sections(self, m: OverlayModel, activity: str) -> tuple[list[str], list[str]]:
        inner = _CARD_W - 2 * _PAD
        notice: list[str] = []
        if activity == "refused" and m.notice:
            notice = _wrap(QFontMetricsF(font(12)), m.notice, inner - 20, 2)
        approval: list[str] = []
        if m.pending_approval is not None:
            approval = _wrap(QFontMetricsF(font(13, QFont.Weight.DemiBold)),
                             m.pending_approval[1], inner - 24, 3)
        return notice, approval

    def _card_height(self, m: OverlayModel, activity: str) -> float:
        notice, approval = self._extra_sections(m, activity)
        h = _PAD + _HEADER_H + 2 * _WHY_LINE + 8
        if m.plan:
            h += _PLAN_H
        h += 6 + _TRAIL_ROWS * _TRAIL_ROW
        if notice:
            h += 10 + len(notice) * 17 + 14
        if approval:
            h += 10 + len(approval) * 18 + 16
        return h + 8 + _FOOTER_H

    def _corner_rect(self, corner: str, w: int, h: int) -> tuple[int, int, int, int]:
        mon = _primary_monitor()
        wl, wt, wr, wb = (mon.work_rect or mon.rect) if mon else (0, 0, 1920, 1032)
        s = mon.scale if mon and mon.scale else 1.0
        gap = round((_EDGE_GAP - _SHADOW) * s)  # the shadow margin may overlap the gap
        left = wl + gap if "left" in corner else wr - w - gap
        top = wt + gap if "top" in corner else wb - h - gap
        return (left, top, left + w, top + h)

    @staticmethod
    def _scale() -> float:
        mon = _primary_monitor()
        return mon.scale if mon and mon.scale else 1.0

    def update_state(self, model: OverlayModel, ghost_pos: tuple[int, int] | None = None,
                     now: float | None = None, presence: float | None = None,
                     dt: float = 0.0, phase: float = 0.0, tone: RGB = CYAN,
                     tone_mix: float = 0.0) -> None:
        """Lay out and show/hide the card. The overlay controller calls this every frame
        with the animation state; a bare call (tests) shows it at full presence."""
        t = time.time() if now is None else now
        self._model, self._now = model, t
        self._phase, self._tone, self._tone_mix = phase, tone, tone_mix
        self._activity = model.activity(t)
        bar_w = self.controls.sync(model)
        if presence is None:
            presence = 1.0 if model.visible(t) else 0.0
        self._presence = presence
        if presence <= 0.0:
            if self.isVisible():
                self.hide()
            if self.controls.isVisible():
                self.controls.hide()
            self._geo = self._bar_geo = None
            return

        s = self._scale()
        w = round((_CARD_W + 2 * _SHADOW) * s)
        h = round((self._card_height(model, self._activity) + 2 * _SHADOW) * s)

        base = self._cfg.bubble_corner
        if model.dodge_until > t:  # our buttons were over the agent's target
            base = _OPPOSITE.get(base, "top-left")
        if ghost_pos is not None:
            l, tp, r, b = self._corner_rect(base, w, h)
            gx, gy = ghost_pos
            dx = max(l - gx, 0, gx - r)
            dy = max(tp - gy, 0, gy - b)
            if (dx * dx + dy * dy) ** 0.5 < _DODGE_DIST * s:
                self._dodge_hold_until = t + _DODGE_HOLD_S
        want = _OPPOSITE.get(base, "top-left") if self._dodge_hold_until > t else base

        if dt <= 0.0:  # direct call: no animation
            self._corner, self._pending_corner, self._swap = want, None, 1.0
        elif want != self._corner or self._pending_corner is not None:
            self._pending_corner = want if want != self._corner else None
            if self._pending_corner is not None:
                self._swap = max(0.0, self._swap - dt / 0.12)
                if self._swap <= 0.0:
                    self._corner, self._pending_corner = want, None
        if self._pending_corner is None and self._swap < 1.0:
            self._swap = min(1.0, self._swap + dt / 0.16)

        rect = self._corner_rect(self._corner, w, h)
        self._last_rect = rect
        if rect != self._geo:
            self._geo = rect
            set_physical_geometry(self, *rect)
        if not self.isVisible():
            self.show()
            set_physical_geometry(self, *rect)

        right = rect[2] - round((_SHADOW + _PAD) * s)
        bw, bh = round(bar_w * s), round((_BTN_H + 2) * s)
        fy = rect[3] - round((_SHADOW + _FOOTER_H / 2) * s)
        bar = (right - bw, fy - bh // 2, right, fy - bh // 2 + bh)
        if bar != self._bar_geo:
            self._bar_geo = bar
            set_physical_geometry(self.controls, *bar)
        if not self.controls.isVisible():
            self.controls.show()
            set_physical_geometry(self.controls, *bar)
        self.controls.set_presence(presence * self._swap)
        self.update()

    def closeEvent(self, ev) -> None:
        self.controls.close()
        super().closeEvent(ev)

    def hideEvent(self, ev) -> None:
        self.controls.hide()
        super().hideEvent(ev)

    # ---- painting -----------------------------------------------------------------
    def _accent(self) -> RGB:
        tone, _ = LOOK.get(self._activity, (None, 1.0))
        return tone if tone is not None else (CYAN if self._activity != "thinking" else VIOLET)

    def _paint_dot(self, p: QPainter, c: QPointF) -> None:
        col = self._accent()
        t = self._now
        if self._activity in ("acting", "observing", "approval"):
            prog = (t % 1.6) / 1.6  # expanding halo
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(col, 120 * (1.0 - prog) ** 2))
            r = 4.0 + 7.0 * prog
            p.drawEllipse(c, r, r)
        elif self._activity == "thinking":
            breath = 0.5 + 0.5 * math.sin(t * 2.4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(col, 50 + 40 * breath))
            p.drawEllipse(c, 7.0, 7.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(col, 255))
        p.drawEllipse(c, 4.0, 4.0)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        if self._forced_color is not None:
            p.fillRect(self.rect(), self._forced_color)
            return
        if self._presence <= 0.003:
            return
        p.setOpacity(self._presence * self._swap)
        m, act = self._model, self._activity

        card = QRectF(_SHADOW, _SHADOW, self.width() - 2 * _SHADOW,
                      self.height() - 2 * _SHADOW)
        radius = 14.0
        p.setPen(Qt.PenStyle.NoPen)  # soft shadow, slightly below the card
        for i in range(1, _SHADOW - 2):
            a = 26.0 * (1.0 - i / (_SHADOW - 2)) ** 2
            p.setBrush(QColor(0, 0, 0, int(a)))
            p.drawRoundedRect(card.adjusted(-i * 0.8, -i * 0.5, i * 0.8, i * 0.9 + 2),
                              radius + i * 0.8, radius + i * 0.8)

        path = QPainterPath()
        path.addRoundedRect(card, radius, radius)
        alpha = max(150, min(255, int(self._cfg.bubble_opacity * 255)))
        p.fillPath(path, QColor(13, 16, 26, alpha))
        sheen = QLinearGradient(card.topLeft(), QPointF(card.left(), card.top() + 60))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 14))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillPath(path, sheen)

        p.save()  # accent line along the top edge, flowing like the border
        p.setClipPath(path)
        acc = QLinearGradient(card.left(), 0, card.right(), 0)
        for i in range(7):
            f = i / 6
            rgb = mix(flow_rgb(f * 0.35 - self._phase), self._tone, self._tone_mix)
            acc.setColorAt(f, qcolor(rgb, 235))
        p.fillRect(QRectF(card.left(), card.top(), card.width(), 3.0), acc)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        x = card.left() + _PAD
        inner = card.width() - 2 * _PAD
        y = card.top() + _PAD

        # header: status dot, title, elapsed time; then client and what it is doing
        self._paint_dot(p, QPointF(x + 5, y + 10))
        elapsed = ""
        elapsed_col = FAINT
        meta = m.approval_meta
        if m.pending_approval is not None and meta is not None and meta.deadline is not None:
            rem = max(0, int(meta.deadline - self._now + 0.99))
            elapsed = f"{rem // 60:02d}:{rem % 60:02d}"
            elapsed_col = qcolor(RED if rem <= 5 else AMBER, 235)
        elif m.started_at is not None:
            secs = max(0, int(self._now - m.started_at))
            elapsed = f"{secs // 60:02d}:{secs % 60:02d}"
        p.setFont(font(12))
        fm_small = QFontMetricsF(font(12))
        ew = fm_small.horizontalAdvance(elapsed) if elapsed else 0.0
        p.setPen(elapsed_col)
        p.drawText(QRectF(card.right() - _PAD - ew, y, ew + 1, 20),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, elapsed)
        title_font = font(13.5, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(TEXT)
        tw = inner - 20 - ew - 8
        p.drawText(QRectF(x + 18, y, tw, 20), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetricsF(title_font).elidedText(title_for(act),
                                                        Qt.TextElideMode.ElideRight, tw))
        sub = subtitle_for(act)
        sub = f"{m.client} · {sub}" if m.client else sub
        p.setFont(font(12))
        p.setPen(MUTED)
        p.drawText(QRectF(x + 18, y + 21, inner - 18, 18), Qt.AlignmentFlag.AlignVCenter,
                   fm_small.elidedText(sub, Qt.TextElideMode.ElideRight, inner - 18))
        y += _HEADER_H

        # why: the agent's own sentence, two lines at most
        why_font = font(14.5, QFont.Weight.DemiBold)
        lines = _wrap(QFontMetricsF(why_font), m.why, inner, 2) if m.why else []
        p.setFont(why_font)
        p.setPen(TEXT if lines else FAINT)
        for i, line in enumerate(lines or [t("label.preparing")]):
            p.drawText(QRectF(x, y + i * _WHY_LINE, inner, _WHY_LINE),
                       Qt.AlignmentFlag.AlignVCenter, line)
        y += 2 * _WHY_LINE + 8
        if m.plan:
            pf = font(12)
            p.setFont(pf)
            p.setPen(QColor(186, 230, 253, 220))
            txt = t("label.step_plan", step=str(m.step), plan=m.plan) if m.step else m.plan
            p.drawText(QRectF(x, y, inner, _PLAN_H), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetricsF(pf).elidedText(txt, Qt.TextElideMode.ElideRight, inner))
            y += _PLAN_H

        # last steps, oldest faded
        y += 6
        steps = list(m.trail)[-_TRAIL_ROWS:]
        tf = font(12.5)
        fm_t = QFontMetricsF(tf)
        p.setFont(tf)
        for i, (summary, ok) in enumerate(steps):
            age = len(steps) - 1 - i
            fade = (1.0, 0.7, 0.45)[min(age, 2)]
            ry = y + i * _TRAIL_ROW
            c = QPointF(x + 6, ry + _TRAIL_ROW / 2)
            col = GREEN if ok else RED
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(col, 45 * fade))
            p.drawEllipse(c, 7.0, 7.0)
            p.setPen(QPen(qcolor(col, 255 * fade), 1.6, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if ok:
                p.drawPolyline([QPointF(c.x() - 3, c.y()), QPointF(c.x() - 0.8, c.y() + 2.4),
                                QPointF(c.x() + 3.2, c.y() - 2.6)])
            else:
                p.drawLine(QPointF(c.x() - 2.5, c.y() - 2.5), QPointF(c.x() + 2.5, c.y() + 2.5))
                p.drawLine(QPointF(c.x() + 2.5, c.y() - 2.5), QPointF(c.x() - 2.5, c.y() + 2.5))
            q = QColor(MUTED)
            q.setAlphaF(fade)
            p.setPen(q)
            p.drawText(QRectF(x + 20, ry, inner - 20, _TRAIL_ROW), Qt.AlignmentFlag.AlignVCenter,
                       fm_t.elidedText(summary, Qt.TextElideMode.ElideRight, inner - 20))
        y += _TRAIL_ROWS * _TRAIL_ROW

        notice, approval = self._extra_sections(m, act)
        app_col = RED if (meta is not None and meta.risk == "high") else AMBER
        for kind, rows, fnt, lh, col in (("notice", notice, font(12), 17, ORANGE),
                                         ("approval", approval,
                                          font(13, QFont.Weight.DemiBold), 18, app_col)):
            if not rows:
                continue
            y += 10
            box_h = len(rows) * lh + (14 if kind == "notice" else 16)
            box = QRectF(x, y, inner, box_h)
            p.setPen(QPen(qcolor(col, 110), 1.0))
            p.setBrush(qcolor(col, 26))
            p.drawRoundedRect(box, 9, 9)
            p.setFont(fnt)
            p.setPen(qcolor(col, 255) if kind == "notice" else TEXT)
            for i, line in enumerate(rows):
                p.drawText(QRectF(x + 12, y + 7 + i * lh, inner - 24, lh),
                           Qt.AlignmentFlag.AlignVCenter, line)
            if kind == "approval" and meta is not None and meta.deadline is not None and meta.timeout_s > 0:
                frac = max(0.0, min(1.0, (meta.deadline - self._now) / meta.timeout_s))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(qcolor(col, 170))
                p.drawRoundedRect(QRectF(x + 6, box.bottom() - 3, (inner - 12) * frac, 2.0), 1, 1)
            y += box_h

        # footer: divider and the stop hint (the buttons are the clickable bar on top)
        y += 8
        p.setPen(QPen(QColor(255, 255, 255, 20), 1.0))
        p.drawLine(QPointF(card.left() + 1, y + 0.5), QPointF(card.right() - 1, y + 0.5))
        if m.pending_approval is None:
            hk = self._cfg.stop_hotkey.replace("+", " + ").title()
            hint = t("hint.stop", hotkey=hk)
            p.setFont(font(11.5))
            p.setPen(FAINT)
            bar_w = self.controls.sync(m)
            avail = inner - bar_w - 10
            p.drawText(QRectF(x, y, avail, _FOOTER_H), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetricsF(font(11.5)).elidedText(hint, Qt.TextElideMode.ElideRight,
                                                            avail))
