"""Qt overlay thread consuming EventBus, with idle-hide and parent-process watchdog."""
from __future__ import annotations

import atexit
import ctypes
import logging
from ctypes import wintypes
import os
import queue
import sys
import threading
import time

from PySide6.QtCore import QTimer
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

        def sync_visibility() -> None:
            now = time.time()
            vis = model.visible(now)
            gpos = ghost.center_physical() if ghost.isVisible() else None
            bubble.update_state(model, ghost_pos=gpos, now=now)
            if vis:
                border.show()
                border.set_active(model.state in ("observing", "acting", "waiting"))
            else:
                border.hide()
                ghost.hide()

        def poll_bus() -> None:
            try:
                changed = False
                while True:
                    try:
                        ev = q.get_nowait()
                    except queue.Empty:
                        break
                    changed = True
                    model.apply(ev)
                    if ev.kind == "action_started" and ev.data.get("point"):
                        pt = ev.data["point"]
                        ghost.move_to(int(pt[0]), int(pt[1]))
                    elif ev.kind == "action_done" and ev.data.get("tool") in ("click", "drag"):
                        ghost.trigger_click(bool(ev.data.get("ok", True)))
                if changed or model.last_activity > 0:
                    sync_visibility()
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

        poll_timer = QTimer()
        poll_timer.setInterval(30)
        poll_timer.timeout.connect(poll_bus)
        poll_timer.start()

        wd_timer = QTimer()
        wd_timer.setInterval(1000)
        wd_timer.timeout.connect(check_parent)
        wd_timer.start()

        ready.set()
        app.exec()

    t = threading.Thread(target=_run, name="openagi-overlay", daemon=True)
    t.start()
    ready.wait(3.0)
    return t
