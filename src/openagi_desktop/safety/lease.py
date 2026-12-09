"""Cross-process input lease: a named mutex plus a named shared-memory holder string.

Windows mutexes are owned by a thread, so each lease runs a dedicated owner thread that
acquires the mutex, holds it, and releases it (on release() or after idle_release_s
without touch()). This also lets release happen from any caller thread.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

log = logging.getLogger(__name__)

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
_k32.WaitForSingleObject.restype = wintypes.DWORD
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CreateFileMappingW.restype = wintypes.HANDLE
_k32.CreateFileMappingW.argtypes = [
    wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    wintypes.LPCWSTR,
]
_k32.MapViewOfFile.restype = wintypes.LPVOID
_k32.MapViewOfFile.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t,
]
_k32.UnmapViewOfFile.argtypes = [wintypes.LPVOID]

WAIT_OBJECT_0 = 0
WAIT_ABANDONED = 0x80
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
PAGE_READWRITE = 0x04
FILE_MAP_ALL_ACCESS = 0xF001F
_SHM_SIZE = 512  # 2-byte length prefix + utf-8 name


def _shm_open(name: str):
    h = _k32.CreateFileMappingW(INVALID_HANDLE_VALUE, None, PAGE_READWRITE, 0, _SHM_SIZE, name)
    if not h:
        return None, None
    view = _k32.MapViewOfFile(h, FILE_MAP_ALL_ACCESS, 0, 0, _SHM_SIZE)
    if not view:
        _k32.CloseHandle(h)
        return None, None
    return h, view


def _shm_close(h, view) -> None:
    if view:
        _k32.UnmapViewOfFile(view)
    if h:
        _k32.CloseHandle(h)


def _shm_write(view, text: str) -> None:
    data = text.encode("utf-8")[: _SHM_SIZE - 2]
    ctypes.memmove(view, len(data).to_bytes(2, "little") + data, len(data) + 2)


def _shm_read(view) -> str:
    n = int.from_bytes(ctypes.string_at(view, 2), "little")
    return ctypes.string_at(view + 2, min(n, _SHM_SIZE - 2)).decode("utf-8", "replace")


class InputLease:
    def __init__(self, name: str = "Local\\openagi-desktop-input",
                 idle_release_s: float = 30.0, client: str = "") -> None:
        self.name = name
        self.idle_release_s = idle_release_s
        self.client = client
        self._lock = threading.Lock()
        self._owner: threading.Thread | None = None
        self._release_ev = threading.Event()
        self._last_touch = 0.0
        # Called (from the owner thread) after a held lease is let go: release() or idle.
        self.on_release: Callable[[], None] | None = None

    @property
    def held(self) -> bool:
        o = self._owner
        return o is not None and o.is_alive()

    def acquire(self) -> tuple[bool, str]:
        """Try to take the lease. Returns (ok, holder_client); holder is us when ok."""
        with self._lock:
            if self._owner is not None and self._owner.is_alive():
                self._last_touch = time.monotonic()
                return True, self.client
            result: list[tuple[bool, str]] = []
            ready = threading.Event()
            self._release_ev = threading.Event()
            self._last_touch = time.monotonic()
            t = threading.Thread(
                target=self._owner_main, args=(result, ready, self._release_ev),
                name="oad-input-lease", daemon=True,
            )
            t.start()
            ready.wait()
            ok, holder = result[0]
            if ok:
                self._owner = t
            return ok, holder

    def touch(self) -> None:
        self._last_touch = time.monotonic()

    def release(self) -> None:
        with self._lock:
            owner, self._owner = self._owner, None
            self._release_ev.set()
        if owner is not None and owner is not threading.current_thread():
            owner.join(timeout=2)

    def _owner_main(self, result, ready, release_ev) -> None:
        mutex = _k32.CreateMutexW(None, False, self.name)
        if not mutex:
            result.append((False, ""))
            ready.set()
            return
        held = False
        h = view = None
        try:
            rc = _k32.WaitForSingleObject(mutex, 0)
            if rc in (WAIT_OBJECT_0, WAIT_ABANDONED):
                held = True
                h, view = _shm_open(self.name + "-holder")
                if view:
                    _shm_write(view, self.client)
                result.append((True, self.client))
                ready.set()
                while not release_ev.is_set():
                    remaining = self._last_touch + self.idle_release_s - time.monotonic()
                    if remaining <= 0:
                        break
                    release_ev.wait(remaining)
            else:
                holder = ""
                rh, rview = _shm_open(self.name + "-holder")
                if rview:
                    holder = _shm_read(rview)
                _shm_close(rh, rview)
                result.append((False, holder))
                ready.set()
        finally:
            if held:
                if view:
                    _shm_write(view, "")
                _k32.ReleaseMutex(mutex)
            _shm_close(h, view)
            _k32.CloseHandle(mutex)
            if not ready.is_set():
                result.append((False, ""))
                ready.set()
            if held and self.on_release is not None:
                try:
                    self.on_release()
                except Exception:
                    log.exception("lease on_release callback failed")
