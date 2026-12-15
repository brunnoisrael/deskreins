"""Dynamic Windows app discovery via PATH, Registry App Paths, and shell:AppsFolder.

Avoids hardcoded alias tables: resolves human-readable app names (e.g. "edge",
"Microsoft Edge", "calculator") to the exact installed executable or AppUserModelID
on the user's machine, in any Windows display language.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import winreg

_CACHE_LOCK = threading.Lock()
_START_APPS_CACHE: list[tuple[str, str]] | None = None  # [(display_name, app_id)]


def _registry_app_paths(query: str) -> list[tuple[str, str]]:
    """Query HKCU/HKLM App Paths for executables matching `query`."""
    q = query.lower().removesuffix(".exe")
    matches: list[tuple[str, str]] = []
    subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, subkey) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    name = winreg.EnumKey(key, i)
                    stem = name.lower().removesuffix(".exe")
                    if q == stem or q in stem:
                        matches.append((name.lower(), name.lower()))
        except OSError:
            continue
    return matches


def _start_apps() -> list[tuple[str, str]]:
    """Return cached (Name, AppID) pairs from Windows Start/AppsFolder."""
    global _START_APPS_CACHE
    with _CACHE_LOCK:
        if _START_APPS_CACHE is not None:
            return _START_APPS_CACHE
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                capture_output=True, text=True, timeout=5.0,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                raw = json.loads(proc.stdout)
                if isinstance(raw, dict):
                    raw = [raw]
                _START_APPS_CACHE = [
                    (str(item["Name"]), str(item["AppID"]))
                    for item in raw if item.get("Name") and item.get("AppID")
                ]
                return _START_APPS_CACHE
        except Exception:
            pass
        _START_APPS_CACHE = []
        return _START_APPS_CACHE


def resolve_installed_app(query: str) -> tuple[str, str] | None:
    """Resolve a bare app name to `(policy_exe, launch_arg)` using OS catalogs.

    Returns None when no matching installed app is found.
    """
    q = (query or "").strip()
    if not q or any(ch in q for ch in "\\/:") or q.startswith("."):
        return None
    q_low = q.lower()
    q_stem = q_low.removesuffix(".exe")

    # 1. PATH lookup
    for cand in (q_low, f"{q_stem}.exe"):
        found = shutil.which(cand)
        if found:
            exe = os.path.basename(found).lower()
            return exe, exe

    # 2. Windows Registry App Paths (exact stem first, then substring)
    reg_hits = _registry_app_paths(q_stem)
    if reg_hits:
        exact = [h for h in reg_hits if h[0].removesuffix(".exe") == q_stem]
        return exact[0] if exact else reg_hits[0]

    # 3. Start Menu / shell:AppsFolder (exact name -> token match -> substring)
    apps = _start_apps()
    for name, app_id in apps:
        if name.lower() == q_low or name.lower() == q_stem:
            return app_id.lower(), f"shell:AppsFolder\\{app_id}"
    for name, app_id in apps:
        tokens = name.lower().split()
        if q_stem in tokens:
            return app_id.lower(), f"shell:AppsFolder\\{app_id}"
    for name, app_id in apps:
        if q_stem in name.lower():
            return app_id.lower(), f"shell:AppsFolder\\{app_id}"

    return None
