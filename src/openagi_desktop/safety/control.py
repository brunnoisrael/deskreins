"""Run state (running / stopped / paused by user) with a stop hotkey and takeover detection.

Physical-input detection uses WH_MOUSE_LL / WH_KEYBOARD_LL hooks and checks the
LLMHF_INJECTED / LLKHF_INJECTED flags, so our own SendInput events are ignored
(GetLastInputInfo cannot tell injected input from physical input).
"""
from __future__ import annotations

import contextlib
import ctypes
import enum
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

    # -- state ---------------------------------------------------------------
    def _maybe_resume_locked(self) -> bool:
        if (self._state is RunState.PAUSED_USER
                and self._clock() - self._last_input >= self._resume_after):
            self._state = RunState.RUNNING
            return True
        return False

    def _publish(self) -> None:
        self._bus.publish("state", run=self._state.value)

    @property
    def state(self) -> RunState:
        with self._cond:
            changed = self._maybe_resume_locked()
            s = self._state
            if changed:
                self._cond.notify_all()
        if changed:
            self._publish()
        return s

    def stop(self) -> None:
        with self._cond:
            self._state = RunState.STOPPED
            self._cond.notify_all()
        try:
            release_all()
        finally:
            self._publish()

    def resume(self) -> None:
        """User-initiated only: leaves STOPPED (or a takeover pause) immediately."""
        with self._cond:
            if self._state is RunState.RUNNING:
                return
            self._state = RunState.RUNNING
            self._cond.notify_all()
        self._publish()

    def user_input(self) -> None:
        """Physical input seen. Pauses if an action is in flight; extends an existing pause."""
        publish = False
        with self._cond:
            if self._state is RunState.STOPPED:
                return
            if self._state is RunState.RUNNING:
                if not self._acting:
                    return
                self._state = RunState.PAUSED_USER
                publish = True
            self._last_input = self._clock()
            self._cond.notify_all()
        if publish:
            self._publish()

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
            self.stop()

    def on_mouse_event(self, flags: int) -> None:
        if not flags & LLMHF_INJECTED:
            self.user_input()

    def on_key_event(self, flags: int) -> None:
        if not flags & LLKHF_INJECTED:
            self.user_input()

    def start_hooks(self, hotkey: str = "ctrl+alt+pause") -> None:
        """Start the message-loop thread owning the hotkey and both low-level hooks."""
        if self._hook_thread is not None:
            return
        mods, vk = parse_hotkey(hotkey)
        ready = threading.Event()
        err: list[str] = []
        t = threading.Thread(target=self._hook_main, args=(mods, vk, ready, err),
                             name="oad-control-hooks", daemon=True)
        self._hook_thread = t
        t.start()
        ready.wait(5)
        if err:
            self._hook_thread = None
            raise OSError(err[0])

    def stop_hooks(self) -> None:
        t, self._hook_thread = self._hook_thread, None
        if t is None:
            return
        ctypes.windll.user32.PostThreadMessageW(self._hook_tid, WM_QUIT, 0, 0)
        t.join(timeout=3)

    def _hook_main(self, mods: int, vk: int, ready: threading.Event, err: list[str]) -> None:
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
            if n >= 0:
                self.on_mouse_event(ctypes.cast(lp, ctypes.POINTER(ctypes.c_uint32))[3])
            return u32.CallNextHookEx(None, n, wp, lp)

        def key_proc(n, wp, lp):
            if n >= 0:
                self.on_key_event(ctypes.cast(lp, ctypes.POINTER(ctypes.c_uint32))[2])
            return u32.CallNextHookEx(None, n, wp, lp)

        mp, kp = HOOKPROC(mouse_proc), HOOKPROC(key_proc)  # keep refs alive
        registered = False
        try:
            if not u32.RegisterHotKey(None, _HOTKEY_ID, mods | MOD_NOREPEAT, vk):
                err.append("RegisterHotKey failed (hotkey already in use?)")
                return
            registered = True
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
                if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                    self.on_hotkey()
        finally:
            for h in hooks:
                u32.UnhookWindowsHookEx(h)
            if registered:
                u32.UnregisterHotKey(None, _HOTKEY_ID)
            ready.set()
