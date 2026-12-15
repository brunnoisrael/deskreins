"""Desktop prompt-injection defenses: datamarking, new-window/toast guard, and provenance."""
from __future__ import annotations

import re

from ..windows import WindowInfo

_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def datamark(text: str, marker: str = "\u2423") -> str:
    """Spotlighting-style datamarking for untrusted screen/UIA/OCR text."""
    if not text:
        return text
    cleaned = _INVISIBLE_RE.sub("", text).replace(marker, " ")
    return marker.join(cleaned.split())


class NewWindowGuard:
    """Detects unexpected top-level windows/toasts that appeared since the last observation."""

    def __init__(self) -> None:
        self._seen_hwnds: set[int] = set()
        self._obs_gen: int = 0

    def record(self, gen: int, windows: list[WindowInfo]) -> None:
        self._obs_gen = gen
        self._seen_hwnds = {w.hwnd for w in windows}

    def check_new_windows(
        self,
        current_windows: list[WindowInfo],
        target_hwnd: int | None,
        self_pid: int,
    ) -> WindowInfo | None:
        """Return a newly appeared window (not target_hwnd, not our overlay) if any."""
        if not self._seen_hwnds:
            return None
        for w in current_windows:
            if w.pid == self_pid:
                continue
            if w.hwnd not in self._seen_hwnds and w.hwnd != target_hwnd:
                return w
        return None


class ProvenanceTracker:
    """Tracks untrusted text/URLs observed in one app to flag suspicious cross-app flows."""

    def __init__(self) -> None:
        self._declared_apps: set[str] = set()
        self._declared_urls: set[str] = set()
        self._observed_urls_by_exe: dict[str, set[str]] = {}

    def set_plan(self, expected_apps: list[str] | None = None, task_text: str = "") -> None:
        self._declared_apps = {a.lower() for a in (expected_apps or []) if a}
        self._declared_urls = set(_URL_RE.findall(task_text or ""))

    def record_observed_text(self, exe: str, text: str) -> None:
        if not exe or not text:
            return
        urls = set(_URL_RE.findall(text))
        if urls:
            self._observed_urls_by_exe.setdefault(exe.lower(), set()).update(urls)

    def is_suspicious_launch(self, target: str) -> str | None:
        """Return a warning reason if launching a URL that appeared on screen but not in the plan."""
        urls = _URL_RE.findall(target or "")
        for url in urls:
            if url in self._declared_urls:
                continue
            for exe, seen in self._observed_urls_by_exe.items():
                if url in seen:
                    return f"URL {url!r} was observed in {exe} and not in the declared task"
        return None
