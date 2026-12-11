"""Save, replace and restore the Windows clipboard (ctypes only).

Used to paste long text: some apps (the WinUI Notepad among them) scramble characters that
arrive faster than they process them, while a paste is one atomic insert. The user's clipboard
is saved first and put back afterwards, and the pasted text is kept out of clipboard history.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
# GDI-handle formats cannot be copied as memory; Windows re-synthesizes them from CF_DIB etc.
_HANDLE_FORMATS = {2, 3, 9, 14, 0x0082, 0x008E}  # BITMAP, METAFILEPICT, PALETTE, ENHMETAFILE, DSP*

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_u32.OpenClipboard.argtypes = [wintypes.HWND]
_u32.GetClipboardData.argtypes = [wintypes.UINT]
_u32.GetClipboardData.restype = wintypes.HANDLE
_u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_u32.SetClipboardData.restype = wintypes.HANDLE
_u32.EnumClipboardFormats.argtypes = [wintypes.UINT]
_u32.EnumClipboardFormats.restype = wintypes.UINT
_u32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_u32.RegisterClipboardFormatW.restype = wintypes.UINT
_k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_k32.GlobalAlloc.restype = wintypes.HGLOBAL
_k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalLock.restype = ctypes.c_void_p
_k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_k32.GlobalSize.argtypes = [wintypes.HGLOBAL]
_k32.GlobalSize.restype = ctypes.c_size_t
_k32.GlobalFree.argtypes = [wintypes.HGLOBAL]


class ClipboardBusy(OSError):
    pass


def _open(timeout: float = 1.0) -> None:
    end = time.monotonic() + timeout
    while not _u32.OpenClipboard(None):
        if time.monotonic() > end:
            raise ClipboardBusy("clipboard is held by another program")
        time.sleep(0.02)


def _put(fmt: int, data: bytes) -> None:
    h = _k32.GlobalAlloc(GMEM_MOVEABLE, max(1, len(data)))
    if not h:
        raise OSError("GlobalAlloc failed")
    p = _k32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    _k32.GlobalUnlock(h)
    if not _u32.SetClipboardData(fmt, h):
        _k32.GlobalFree(h)  # ownership passes to the system only on success


def _snapshot() -> list[tuple[int, bytes]]:
    saved: list[tuple[int, bytes]] = []
    fmt = 0
    while fmt := _u32.EnumClipboardFormats(fmt):
        if fmt in _HANDLE_FORMATS:
            continue
        h = _u32.GetClipboardData(fmt)
        if not h:
            continue
        size = _k32.GlobalSize(h)
        p = _k32.GlobalLock(h) if size else None
        if not p:
            continue
        try:
            saved.append((fmt, ctypes.string_at(p, size)))
        finally:
            _k32.GlobalUnlock(h)
    return saved


def _no_history() -> None:
    # Documented opt-outs honoured by Win+V history and cloud clipboard.
    _put(_u32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), b"\0")
    _put(_u32.RegisterClipboardFormatW("CanIncludeInClipboardHistory"), b"\0\0\0\0")
    _put(_u32.RegisterClipboardFormatW("CanUploadToCloudClipboard"), b"\0\0\0\0")


def swap_text(text: str) -> list[tuple[int, bytes]]:
    """Put `text` on the clipboard; return what was there for `restore`."""
    _open()
    try:
        saved = _snapshot()
        _u32.EmptyClipboard()
        _put(CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
        _no_history()
    finally:
        _u32.CloseClipboard()
    return saved


def restore(saved: list[tuple[int, bytes]]) -> None:
    _open(timeout=2.0)
    try:
        _u32.EmptyClipboard()
        for fmt, data in saved:
            _put(fmt, data)
    finally:
        _u32.CloseClipboard()
