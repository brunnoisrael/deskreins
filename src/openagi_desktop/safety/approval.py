"""Blocking approval requests answered by the overlay."""
from __future__ import annotations

import threading
import uuid

from ..events import EventBus
from .policy import AppPolicy

_ANSWERS = {"once", "always", "deny"}


class ApprovalBroker:
    def __init__(self, bus: EventBus, policy: AppPolicy) -> None:
        self._bus = bus
        self._policy = policy
        self._pending: dict[str, tuple[threading.Event, list[str]]] = {}
        self._lock = threading.Lock()

    def request(self, exe: str, timeout_s: float = 30.0) -> str:
        if not exe or not exe.strip():
            return "deny"
        rid = uuid.uuid4().hex
        ev, box = threading.Event(), []
        with self._lock:
            self._pending[rid] = (ev, box)
        try:
            self._bus.publish("approval_request", exe=exe, request_id=rid)
            if not ev.wait(timeout_s):
                return "timeout"
            ans = box[0]
        finally:
            with self._lock:
                self._pending.pop(rid, None)
        if ans == "once":
            self._policy.allow_once(exe)
        elif ans == "always":
            self._policy.allow_always(exe)
        else:
            self._policy.deny(exe)
        return ans

    def answer(self, request_id: str, answer: str) -> None:
        if answer not in _ANSWERS:
            answer = "deny"
        with self._lock:
            entry = self._pending.get(request_id)
        if entry is None:
            return
        ev, box = entry
        if not box:
            box.append(answer)
            self._bus.publish("approval_answer", request_id=request_id, answer=answer)
        ev.set()
