"""Qt overlay thread consuming EventBus, with idle-hide and parent-process watchdog."""
from __future__ import annotations

import ctypes
import logging
import math
import os
import queue
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from ..config import Config
from ..dpi import enable_dpi_awareness
from ..events import EventBus
from ..safety.approval import ApprovalBroker
from ..safety.control import ControlState, RunState
from .border import BorderSet
from .bubble import Bubble
from .ghost import Ghost
from .state import OverlayModel
from .style import CYAN, LOOK, RGB, approach, approach_rgb

log = logging.getLogger(__name__)

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


def _parent_alive(ppid: int) -> bool:
    if ppid <= 0:
        return False
    if sys.platform != "win32":
        try:
            os.kill(ppid, 0)
            return True
        except OSError:
            return False
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, ppid)
    if not h:
        return False
    try:
        code = wintypes.DWORD(0)
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return False
        return code.value == _STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def stop_resume_action(run: RunState, shown: str) -> str | None:
    """What a Stop/Resume click does. Resume only a real stop the button was already
    showing as "Retomar"; PAUSED_USER (set by the very mouse press on this button, or
    any takeover) means the user wants it stopped, never resumed."""
    if run is RunState.STOPPED:
        return "resume" if shown == "stopped" else None
    return "stop"


class Animator:
    """Frame-by-frame animation state of the overlay (pure, no Qt). Every value glides to
    its target, so state changes never show up as blinks."""

    FADE_IN_S = 0.10
    FADE_OUT_S = 0.30

    def __init__(self) -> None:
        self.presence = 0.0
        self.intensity = 0.6
        self.breath = 1.0
        self.tone: RGB = CYAN
        self.tone_mix = 0.0
        self.phase = 0.0
        self.speed = 1.0 / 12.0

    @property
    def level(self) -> float:
        return self.intensity * self.breath

    def step(self, model: OverlayModel, now: float, dt: float) -> None:
        dt = max(0.0, min(dt, 0.1))
        target = 1.0 if model.visible(now) else 0.0
        tau = self.FADE_IN_S if target > self.presence else self.FADE_OUT_S
        self.presence = approach(self.presence, target, dt, tau)
        if abs(self.presence - target) < 0.004:
            self.presence = target
        act = model.activity(now)
        tone, intensity = LOOK.get(act, (None, 0.6))
        if tone is not None:
            self.tone = approach_rgb(self.tone, tone, dt, 0.2)
        self.tone_mix = approach(self.tone_mix, 1.0 if tone is not None else 0.0, dt, 0.35)
        self.intensity = approach(self.intensity, intensity, dt, 0.45)
        self.breath = 0.88 + 0.12 * math.sin(now * 2.0 * math.pi / 3.4)
        busy = act in ("acting", "observing")
        self.speed = approach(self.speed, 1.0 / (6.0 if busy else 14.0), dt, 0.8)
        self.phase = (self.phase + dt * self.speed) % 1.0


def start_overlay(bus: EventBus, cfg: Config, broker: ApprovalBroker,
                  control: ControlState) -> threading.Thread:
    """Start the overlay Qt thread (daemon) and wait briefly for it to initialize."""
    ready = threading.Event()
    ppid = os.getppid()

    def _run() -> None:
        enable_dpi_awareness()
        app = QApplication.instance() or QApplication(sys.argv[:1])
        app.setQuitOnLastWindowClosed(False)

        q = bus.subscribe()
        model = OverlayModel()
        border = BorderSet()
        ghost = Ghost()

        def on_stop_resume() -> None:
            act = stop_resume_action(control.state, model.state)
            if act == "resume":
                control.resume()
            elif act == "stop":
                control.stop()

        bubble = Bubble(cfg, on_stop_resume, broker.answer)
        if not all((all(w.affinity_ok for w in border.windows), bubble.affinity_ok, bubble.controls.affinity_ok,
                    ghost.affinity_ok)):
            # The overlay would show up in the agent's screenshots: say so loudly.
            log.warning("overlay could not be excluded from screen capture "
                        "(SetWindowDisplayAffinity failed); screenshots may include it")
            bus.publish("state", warning="overlay visible in screenshots")

        anim = Animator()
        last = [time.monotonic()]

        def frame() -> None:
            """One frame (~60 fps): drain events, glide the animation, repaint."""
            try:
                while True:
                    try:
                        ev = q.get_nowait()
                    except queue.Empty:
                        break
                    model.apply(ev)
                    if (ev.kind == "action_started" and ev.data.get("point")
                            and ev.data.get("route") != "background"):
                        pt = ev.data["point"]
                        ghost.move_to(int(pt[0]), int(pt[1]))
                    elif ev.kind == "action_done" and ev.data.get("tool") in ("click", "drag"):
                        ghost.trigger_click(bool(ev.data.get("ok", True)))
                mono = time.monotonic()
                dt, last[0] = mono - last[0], mono
                now = time.time()
                was = anim.presence
                anim.step(model, now, dt)
                if anim.presence <= 0.0:
                    if was > 0.0 or bubble.isVisible():
                        border.hide()
                        ghost.hide()
                        bubble.update_state(model, now=now, presence=0.0)
                    return
                border.show()
                border.set_visual(anim.phase, anim.presence, anim.level, anim.tone, anim.tone_mix)
                ghost.set_presence(anim.presence)
                ghost.tick()
                gpos = ghost.center_physical() if ghost.isVisible() else None
                bubble.update_state(model, ghost_pos=gpos, now=now, presence=anim.presence,
                                    dt=dt, phase=anim.phase, tone=anim.tone,
                                    tone_mix=anim.tone_mix)
            except RuntimeError:
                pass

        def check_parent() -> None:
            if not _parent_alive(ppid):
                cleanup()
                app.quit()

        def cleanup() -> None:
            try:
                border.close()
                bubble.close()
                ghost.close()
            except Exception:
                pass

        frame_timer = QTimer()
        frame_timer.setTimerType(Qt.TimerType.PreciseTimer)
        frame_timer.setInterval(16)
        frame_timer.timeout.connect(frame)
        frame_timer.start()

        wd_timer = QTimer()
        wd_timer.setInterval(1000)
        wd_timer.timeout.connect(check_parent)
        wd_timer.start()

        ready.set()
        app.exec()

    t = threading.Thread(target=_run, name="deskreins-overlay", daemon=True)
    t.start()
    ready.wait(3.0)
    return t
