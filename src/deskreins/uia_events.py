"""UIA event-assisted settle monitor (StructureChanged / FocusChanged + quiescence)."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable


class UiaEventCounter:
    """Thread-safe monotonic counter incremented by UIA event callbacks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count = 0
        self._last_ts = 0.0

    def bump(self) -> None:
        with self._lock:
            self._count += 1
            self._last_ts = time.monotonic()

    @property
    def count(self) -> int:
        with self._lock:
            return self._count

    def quiet_for(self, seconds: float) -> bool:
        with self._lock:
            return (time.monotonic() - self._last_ts) >= seconds


def wait_quiescence(
    event_counter: UiaEventCounter | None,
    frame_differs: Callable[[], bool],
    sleep_fn: Callable[[float], None],
    *,
    min_s: float = 0.15,
    step_s: float = 0.10,
    nochange_s: float = 0.60,
    max_s: float = 2.0,
) -> tuple[float, bool]:
    """Wait until UIA events and screen frames are quiescent, or until `max_s`."""
    waited = 0.0
    saw_change = False
    while waited < max_s:
        sleep_fn(step_s)
        waited += step_s
        ev_active = event_counter is not None and not event_counter.quiet_for(min_s)
        if ev_active or frame_differs():
            saw_change = True
            continue
        if saw_change and waited >= min_s:
            return waited, True
        if not saw_change and waited >= nochange_s:
            return waited, True
    return waited, False
