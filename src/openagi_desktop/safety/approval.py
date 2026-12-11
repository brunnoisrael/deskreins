"""Blocking confirmations answered by the user in the overlay (never by the model)."""
from __future__ import annotations

import threading
import uuid

from ..events import EventBus

_ANSWERS = {"once", "always", "deny"}


class ApprovalBroker:
    def __init__(self, bus: EventBus, policy: object | None = None) -> None:
        self._bus = bus
        self._pending: dict[str, tuple[threading.Event, list[str]]] = {}
        self._lock = threading.Lock()

    def ask(self, prompt: str, timeout_s: float = 30.0) -> str:
        """Show `prompt` with Uma vez / Sempre / Negar and wait. Returns once|always|deny|timeout."""
        if not prompt or not prompt.strip():
            return "deny"
        rid = uuid.uuid4().hex
        ev, box = threading.Event(), []
        with self._lock:
            self._pending[rid] = (ev, box)
        try:
            self._bus.publish("approval_request", prompt=prompt, request_id=rid)
            if not ev.wait(timeout_s):
                with self._lock:
                    late = bool(box)
                    if not late:
                        box.append("timeout")  # a late answer() is now ignored
                if not late:
                    self._bus.publish("approval_answer", request_id=rid, answer="timeout")
                    return "timeout"
            ans = box[0]
        finally:
            with self._lock:
                self._pending.pop(rid, None)
        return ans

    def answer(self, request_id: str, answer: str) -> None:
        if answer not in _ANSWERS:
            answer = "deny"
        with self._lock:
            entry = self._pending.get(request_id)
            if entry is None:
                return
            ev, box = entry
            first = not box
            if first:
                box.append(answer)
        if first:
            self._bus.publish("approval_answer", request_id=request_id, answer=answer)
        ev.set()
