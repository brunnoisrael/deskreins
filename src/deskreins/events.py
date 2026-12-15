"""Thread-safe fan-out event bus feeding the overlay and the action log."""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field

KINDS = (
    "intent", "plan", "waiting", "action_started", "action_done", "observation",
    "blocked", "approval_request", "approval_answer", "overlay_dodge", "state", "client",
)


@dataclass(frozen=True)
class Event:
    kind: str
    data: dict = field(default_factory=dict)
    ts: float = 0.0


class EventBus:
    def __init__(self) -> None:
        self._subs: list[queue.Queue[Event]] = []
        self._lock = threading.Lock()

    def subscribe(self) -> queue.Queue[Event]:
        q: queue.Queue[Event] = queue.Queue()
        with self._lock:
            self._subs.append(q)
        return q

    def publish(self, kind: str, **data) -> Event:
        ev = Event(kind=kind, data=data, ts=time.time())
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            q.put_nowait(ev)
        return ev
