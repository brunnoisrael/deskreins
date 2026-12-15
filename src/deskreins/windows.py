"""Window enumeration, focus, launch and elevation checks (ctypes)."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

from .capture import list_monitors
from .dpi import enable_dpi_awareness

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    exe: str  # lowercase basename
    pid: int
    rect: Rect
    elevated: bool
    monitor: int


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

HWND = wintypes.HWND
user32.IsWindowVisible.argtypes = [HWND]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.GetWindowTextW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.GetForegroundWindow.restype = HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = HWND
user32.GetAncestor.argtypes = [HWND, wintypes.UINT]
user32.GetAncestor.restype = HWND
user32.SetForegroundWindow.argtypes = [HWND]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.IsIconic.argtypes = [HWND]
user32.IsWindow.argtypes = [HWND]
user32.BringWindowToTop.argtypes = [HWND]
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.GetTopWindow.argtypes = [HWND]
user32.GetTopWindow.restype = HWND
user32.GetWindow.argtypes = [HWND, wintypes.UINT]
user32.GetWindow.restype = HWND
_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)
user32.EnumChildWindows.argtypes = [HWND, _WNDENUMPROC, wintypes.LPARAM]
user32.EnumChildWindows.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.GetProcessId.argtypes = [wintypes.HANDLE]
kernel32.GetProcessId.restype = wintypes.DWORD
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)

_GWL_STYLE, _GWL_EXSTYLE = -16, -20
_WS_CHILD = 0x40000000
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000
_GA_ROOT, _GA_ROOTOWNER = 2, 3
_GW_HWNDNEXT, _GW_OWNER = 2, 4
_SW_RESTORE = 9
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TOKEN_QUERY = 0x8
_TokenElevation = 20
_TokenIntegrityLevel = 25
_SECURITY_MANDATORY_HIGH_RID = 0x3000
_DWMWA_CLOAKED = 14

try:
    _dwm = ctypes.WinDLL("dwmapi")
    _dwm.DwmGetWindowAttribute.argtypes = [HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
except OSError:  # pragma: no cover
    _dwm = None


def _is_cloaked(hwnd: int) -> bool:
    if _dwm is None:
        return False
    v = wintypes.DWORD(0)
    if _dwm.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(v), 4) != 0:
        return False
    return v.value != 0


def _title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _exe(pid: int) -> str:
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def _token_elevated(process_handle) -> bool | None:
    tok = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process_handle, _TOKEN_QUERY, ctypes.byref(tok)):
        return None
    try:
        val = wintypes.DWORD(0)
        ret = wintypes.DWORD(0)
        if not advapi32.GetTokenInformation(
                tok, _TokenElevation, ctypes.byref(val), ctypes.sizeof(val), ctypes.byref(ret)):
            return None
        return bool(val.value)
    finally:
        kernel32.CloseHandle(tok)


def _token_integrity_level(process_handle) -> int | None:
    """Return the Mandatory Integrity Level RID (e.g. 0x2000 Medium, 0x3000 High), or None."""
    tok = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process_handle, _TOKEN_QUERY, ctypes.byref(tok)):
        return None
    try:
        needed = wintypes.DWORD(0)
        advapi32.GetTokenInformation(tok, _TokenIntegrityLevel, None, 0, ctypes.byref(needed))
        if needed.value <= 0:
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(
                tok, _TokenIntegrityLevel, buf, needed.value, ctypes.byref(needed)):
            return None
        sid_ptr = ctypes.c_void_p.from_buffer(buf).value
        if not sid_ptr:
            return None
        cnt_ptr = advapi32.GetSidSubAuthorityCount(sid_ptr)
        if not cnt_ptr or cnt_ptr[0] == 0:
            return None
        rid_ptr = advapi32.GetSidSubAuthority(sid_ptr, cnt_ptr[0] - 1)
        return int(rid_ptr[0]) if rid_ptr else None
    finally:
        kernel32.CloseHandle(tok)


def integrity_level(pid: int) -> int | None:
    """Integrity RID of `pid`, or None if inaccessible (access denied => higher/protected)."""
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return None
    try:
        return _token_integrity_level(h)
    finally:
        kernel32.CloseHandle(h)


def self_integrity_level() -> int:
    il = _token_integrity_level(kernel32.GetCurrentProcess())
    return il if il is not None else 0x2000


def is_elevated(pid: int) -> bool:
    """True if the process token is elevated or at High+ integrity (UIPI-blocked).
    Access denied (cannot inspect) => True."""
    h = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return True
    try:
        r = _token_elevated(h)
        if r is None or r:
            return True
        il = _token_integrity_level(h)
        if il is not None and il >= _SECURITY_MANDATORY_HIGH_RID:
            return True
        return False
    finally:
        kernel32.CloseHandle(h)


def self_is_elevated() -> bool:
    r = _token_elevated(kernel32.GetCurrentProcess())
    if r:
        return True
    return self_integrity_level() >= _SECURITY_MANDATORY_HIGH_RID


def _rect(hwnd: int) -> Rect:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def _monitor_index(rect: Rect, monitors) -> int:
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    for m in monitors:
        l, t, r, b = m.rect
        if l <= cx < r and t <= cy < b:
            return m.index
    best, best_d = 0, None
    for m in monitors:  # nearest by center distance
        l, t, r, b = m.rect
        d = (cx - (l + r) / 2) ** 2 + (cy - (t + b) / 2) ** 2
        if best_d is None or d < best_d:
            best, best_d = m.index, d
    return best


def _resolve_uwp_pid(hwnd: int, host_pid: int) -> int | None:
    """For ApplicationFrameHost windows, find the hosted CoreWindow's real process PID."""
    found: list[int] = []

    def _cb(chwnd, _lparam):
        cpid = _pid(chwnd)
        if cpid and cpid != host_pid:
            found.append(cpid)
            return False  # stop enumeration
        return True

    user32.EnumChildWindows(hwnd, _WNDENUMPROC(_cb), 0)
    return found[0] if found else None


def _info(hwnd: int, monitors, elev_cache: dict | None = None) -> WindowInfo:
    pid = _pid(hwnd)
    exe = _exe(pid)
    if exe == "applicationframehost.exe":
        real_pid = _resolve_uwp_pid(hwnd, pid)
        if real_pid is not None:
            pid = real_pid
            exe = _exe(pid) or exe
    if elev_cache is not None and pid in elev_cache:
        elev = elev_cache[pid]
    else:
        elev = is_elevated(pid)
        if elev_cache is not None:
            elev_cache[pid] = elev
    rect = _rect(hwnd)
    return WindowInfo(hwnd, _title(hwnd), exe, pid, rect, elev, _monitor_index(rect, monitors))


def list_windows() -> list[WindowInfo]:
    """Visible, non-tool, titled, non-cloaked top-level windows in z-order (top first)."""
    enable_dpi_awareness()
    monitors = list_monitors()
    cache: dict[int, bool] = {}
    out: list[WindowInfo] = []
    hwnd = user32.GetTopWindow(None)
    while hwnd:
        try:
            if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, _GW_OWNER):
                ex = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
                st = user32.GetWindowLongW(hwnd, _GWL_STYLE)
                if (not ex & _WS_EX_TOOLWINDOW and not ex & _WS_EX_NOACTIVATE
                        and not st & _WS_CHILD and _title(hwnd) and not _is_cloaked(hwnd)):
                    out.append(_info(hwnd, monitors, cache))
        except OSError:
            pass
        hwnd = user32.GetWindow(hwnd, _GW_HWNDNEXT)
    return out


def list_guard_windows() -> list[WindowInfo]:
    """Visible non-cloaked top-level windows including owned dialogs, tool windows and toasts."""
    enable_dpi_awareness()
    monitors = list_monitors()
    cache: dict[int, bool] = {}
    out: list[WindowInfo] = []
    hwnd = user32.GetTopWindow(None)
    while hwnd:
        try:
            if user32.IsWindowVisible(hwnd) and not _is_cloaked(hwnd):
                st = user32.GetWindowLongW(hwnd, _GWL_STYLE)
                if not st & _WS_CHILD:
                    l, t, r, b = _rect(hwnd)
                    if r > l and b > t:
                        out.append(_info(hwnd, monitors, cache))
        except OSError:
            pass
        hwnd = user32.GetWindow(hwnd, _GW_HWNDNEXT)
    return out


def foreground() -> WindowInfo | None:
    enable_dpi_awareness()
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    return _info(hwnd, list_monitors())


def window_at(px: int, py: int) -> WindowInfo | None:
    enable_dpi_awareness()
    hwnd = user32.WindowFromPoint(wintypes.POINT(px, py))
    if not hwnd:
        return None
    root = user32.GetAncestor(hwnd, _GA_ROOTOWNER) or hwnd
    return _info(root, list_monitors())


def focus(hwnd: int) -> bool:
    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, _SW_RESTORE)
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    cur = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(fg_tid) and fg_tid != cur and user32.AttachThreadInput(cur, fg_tid, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(cur, fg_tid, False)
    return user32.GetForegroundWindow() == hwnd


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR), ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY), ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE),
    ]


shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
shell32.ShellExecuteExW.restype = wintypes.BOOL

_SEE_MASK_NOCLOSEPROCESS = 0x40
_SEE_MASK_FLAG_NO_UI = 0x400


def launch(app: str) -> int:
    """Launch an exe name, full path or shell:AppsFolder\\... item. Returns pid (0 if unknown)."""
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_FLAG_NO_UI
    info.lpVerb = "open"
    info.lpFile = app
    info.nShow = 1
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        raise OSError(ctypes.get_last_error(), f"cannot launch {app!r}")
    pid = 0
    if info.hProcess:
        pid = kernel32.GetProcessId(info.hProcess)
        kernel32.CloseHandle(info.hProcess)
    return int(pid)
