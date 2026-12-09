"""Run state (running / stopped / paused by user) with a stop hotkey and takeover detection.

Physical-input detection uses WH_MOUSE_LL / WH_KEYBOARD_LL hooks and checks the
LLMHF_INJECTED / LLKHF_INJECTED flags, so our own SendInput events are ignored
(GetLastInputInfo cannot tell injected input from physical input).
"""
from __future__ import annotations

import contextlib
import ctypes
import enum
import logging
import threading
import time
from ctypes import wintypes

from ..events import EventBus
from ..input import release_all
from ..keys import parse_keys

LLMHF_INJECTED = 0x01
LLKHF_INJECTED = 0x10
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
_MOD_FLAGS = {0x11: MOD_CONTROL, 0x12: MOD_ALT, 0x10: MOD_SHIFT}

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
_HOTKEY_ID = 0x0A61
VK_CANCEL = 0x03
VK_PAUSE = 0x13
log = logging.getLogger(__name__)


class RunState(enum.Enum):
    RUNNING = "running"
    STOPPED = "stopped"
    PAUSED_USER = "paused_user"


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+pause' -> (modifier flags, vk). The last key must be a non-modifier."""
    vks = parse_keys(spec)
    if not vks or vks[-1] in _MOD_FLAGS:
        raise ValueError(f"hotkey needs a non-modifier key: {spec!r}")
    mods = 0
    for vk in vks[:-1]:
        mods |= _MOD_FLAGS[vk]
    return mods, vks[-1]


def hotkey_registrations(spec: str) -> list[tuple[int, int]]:
    """RegisterHotKey (mods, vk) pairs. Ctrl+Pause is delivered as VK_CANCEL, so register both."""
    mods, vk = parse_hotkey(spec)
    regs = [(mods, vk)]
    if vk == VK_PAUSE and mods & MOD_CONTROL:
        regs.append((mods, VK_CANCEL))
    return regs


class ControlState:
    def __init__(self, bus: EventBus, resume_after_s: float = 3.0, clock=time.monotonic) -> None:
        self._bus = bus
        self._resume_after = resume_after_s
        self._clock = clock
        self._cond = threading.Condition()
        self._state = RunState.RUNNING
        self._last_input = 0.0
        self._acting = 0
        self._hook_thread: threading.Thread | None = None
        self._hook_tid = 0
        self._seq = 0
        self._timer: threading.Timer | None = None

    # -- state ---------------------------------------------------------------
    def _publish_locked(self) -> None:
        """Publish the current state. Caller holds self._cond so events stay ordered by seq."""
        self._seq += 1
        self._bus.publish("state", run=self._state.value, seq=self._seq)

    def _cancel_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer_locked(self, delay: float) -> None:
        self._cancel_timer_locked()
        t: threading.Timer = threading.Timer(
            max(delay, 0.0) + 0.01, lambda: self._on_timer(t))
        t.daemon = True
        self._timer = t
        t.start()

    def _on_timer(self, me: threading.Timer | None = None) -> None:
        with self._cond:
            if me is not None and self._timer is not me:
                return  # stale callback: a newer timer (or none) owns the slot
            self._timer = None
            if self._state is not RunState.PAUSED_USER:
                return
            left = self._resume_after - (self._clock() - self._last_input)
            if left > 0:
                self._arm_timer_locked(left)
                return
            self._state = RunState.RUNNING
            self._cond.notify_all()
            self._publish_locked()

    def _maybe_resume_locked(self) -> bool:
        if (self._state is RunState.PAUSED_USER
                and self._clock() - self._last_input >= self._resume_after):
            self._state = RunState.RUNNING
            self._cancel_timer_locked()
            self._publish_locked()
            return True
        return False

    @property
    def state(self) -> RunState:
        with self._cond:
            if self._maybe_resume_locked():
                self._cond.notify_all()
            return self._state

    def stop(self, background: bool = False) -> None:
        """Enter STOPPED and release held input. background=True (hook thread) only flips
        state here and runs release_all on a worker so the LL hooks never block."""
        with self._cond:
            self._state = RunState.STOPPED
            self._cancel_timer_locked()
            self._cond.notify_all()
            self._publish_locked()
        if background:
            threading.Thread(target=self._release, name="oad-stop-release", daemon=True).start()
        else:
            self._release()

    @staticmethod
    def _release() -> None:
        try:
            release_all()
        except Exception:
            log.exception("release_all failed while stopping")

    def resume(self) -> None:
        """User-initiated only: leaves STOPPED (or a takeover pause) immediately."""
        with self._cond:
            if self._state is RunState.RUNNING:
                return
            self._state = RunState.RUNNING
            self._cancel_timer_locked()
            self._cond.notify_all()
            self._publish_locked()

    def user_input(self) -> None:
        """Physical input seen. Pauses if an action is in flight; extends an existing pause."""
        with self._cond:
            if self._state is RunState.STOPPED:
                return
            if self._state is RunState.RUNNING:
                if not self._acting:
                    return
                self._state = RunState.PAUSED_USER
                self._publish_locked()
            self._last_input = self._clock()
            if self._timer is None:  # _on_timer re-arms for the remainder itself
                self._arm_timer_locked(self._resume_after)
            self._cond.notify_all()

    @contextlib.contextmanager
    def acting(self):
        with self._cond:
            self._acting += 1
        try:
            yield
        finally:
            with self._cond:
                self._acting -= 1

    def gate(self, timeout_s: float = 60.0) -> RunState:
        """STOPPED returns at once; PAUSED_USER blocks until quiet (or timeout)."""
        deadline = time.monotonic() + timeout_s
        while True:
            s = self.state
            if s is not RunState.PAUSED_USER:
                return s
            left = deadline - time.monotonic()
            if left <= 0:
                return s
            with self._cond:
                self._cond.wait(min(left, 0.05))

    # -- hotkey / hooks --------------------------------------------------------
    def on_hotkey(self) -> None:
        if self.state is RunState.STOPPED:
            self.resume()
        else:
            self.stop(background=True)  # runs on the hook thread: never block it

    def on_mouse_event(self, flags: int) -> None:
        if not flags & LLMHF_INJECTED:
            self.user_input()

    def on_key_event(self, flags: int) -> None:
        if not flags & LLKHF_INJECTED:
            self.user_input()

    @property
    def hooks_running(self) -> bool:
        """True while the hotkey/takeover hook thread is alive (the stop hotkey works)."""
        t = self._hook_thread
        return t is not None and t.is_alive()

    def start_hooks(self, hotkey: str = "ctrl+alt+pause") -> None:
        """Start the message-loop thread owning the hotkey and both low-level hooks."""
        if self._hook_thread is not None:
            if self._hook_thread.is_alive():
                return
            self._hook_thread = None  # died earlier: restart
        regs = hotkey_registrations(hotkey)
        ready = threading.Event()
        err: list[str] = []
        t = self._spawn_hook_thread(regs, ready, err)
        self._hook_thread = t
        if not ready.wait(5):
            self._hook_thread = None
            raise RuntimeError("control hooks did not start within 5 s")
        if err:
            self._hook_thread = None
            raise OSError(err[0])

    def _spawn_hook_thread(self, regs, ready: threading.Event, err: list[str]) -> threading.Thread:
        t = threading.Thread(target=self._hook_main, args=(regs, ready, err),
                             name="oad-control-hooks", daemon=True)
        t.start()
        return t

    def stop_hooks(self) -> None:
        t, self._hook_thread = self._hook_thread, None
        if t is None:
            return
        if t.is_alive() and not ctypes.windll.user32.PostThreadMessageW(
                self._hook_tid, WM_QUIT, 0, 0):
            log.warning("PostThreadMessageW(WM_QUIT) failed: %s", ctypes.get_last_error())
        t.join(timeout=3)
        if t.is_alive():
            log.warning("control hook thread did not exit within 3 s")

    def _hook_main(self, regs, ready: threading.Event, err: list[str]) -> None:
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        u32.SetWindowsHookExW.restype = wintypes.HHOOK
        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u32.CallNextHookEx.restype = LRESULT
        u32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        k32.GetModuleHandleW.restype = wintypes.HINSTANCE
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        self._hook_tid = k32.GetCurrentThreadId()
        hooks: list = []

        def mouse_proc(n, wp, lp):
            try:
                if n >= 0:
                    self.on_mouse_event(ctypes.cast(lp, ctypes.POINTER(ctypes.c_uint32))[3])
            except Exception:
                log.exception("mouse hook handler failed")
            return u32.CallNextHookEx(None, n, wp, lp)

        def key_proc(n, wp, lp):
            try:
                if n >= 0:
                    self.on_key_event(ctypes.cast(lp, ctypes.POINTER(ctypes.c_uint32))[2])
            except Exception:
                log.exception("key hook handler failed")
            return u32.CallNextHookEx(None, n, wp, lp)

        mp, kp = HOOKPROC(mouse_proc), HOOKPROC(key_proc)  # keep refs alive
        registered: list[int] = []
        try:
            for i, (mods, vk) in enumerate(regs):
                hid = _HOTKEY_ID + i
                if u32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                    registered.append(hid)
                elif i == 0:
                    err.append("RegisterHotKey failed (hotkey already in use?)")
                    return
                else:
                    log.warning("secondary hotkey registration failed (vk=%#x)", vk)
            hinst = k32.GetModuleHandleW(None)
            for kind, proc in ((WH_MOUSE_LL, mp), (WH_KEYBOARD_LL, kp)):
                h = u32.SetWindowsHookExW(kind, proc, hinst, 0)
                if not h:
                    err.append("SetWindowsHookExW failed")
                    return
                hooks.append(h)
            ready.set()
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                try:
                    if msg.message == WM_HOTKEY and msg.wParam in registered:
                        self.on_hotkey()
                except Exception:
                    log.exception("hotkey handler failed")
        finally:
            for h in hooks:
                u32.UnhookWindowsHookEx(h)
            for hid in registered:
                u32.UnregisterHotKey(None, hid)
            ready.set()
