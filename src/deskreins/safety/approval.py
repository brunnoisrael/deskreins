"""Blocking confirmations answered by the user in the overlay (never by the model)."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Callable

from ..events import EventBus

_ANSWERS = {"once", "always", "deny"}


class ApprovalBroker:
    def __init__(
        self,
        bus: EventBus,
        policy: object | None = None,
        overlay_available: Callable[[], bool] | None = None,
    ) -> None:
        self._bus = bus
        self._overlay_available = overlay_available
        self._pending: dict[str, tuple[threading.Event, list[str]]] = {}
        self._lock = threading.Lock()

    def ask(
        self,
        prompt: str,
        timeout_s: float = 30.0,
        *,
        kind: str = "consequential",
        allow_always: bool = True,
        risk: str = "",
        provenance: str = "",
    ) -> str:
        """Show `prompt` in the overlay and wait. Returns once|always|deny|timeout|stopped|no_overlay."""
        if not prompt or not prompt.strip():
            return "deny"
        if self._overlay_available is not None and not self._overlay_available():
            return "no_overlay"
        rid = uuid.uuid4().hex
        ev, box = threading.Event(), []
        with self._lock:
            self._pending[rid] = (ev, box)
        try:
            self._bus.publish(
                "approval_request",
                prompt=prompt,
                request_id=rid,
                timeout_s=float(timeout_s),
                category=kind,
                allow_always=bool(allow_always),
                risk=risk,
                provenance=provenance,
            )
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

    def cancel_all(self, reason: str = "stopped") -> None:
        """Wake any pending ask() calls immediately (e.g. when Stop is pressed)."""
        with self._lock:
            items = list(self._pending.items())
            for _rid, (ev, box) in items:
                if not box:
                    box.append(reason)
                ev.set()
        for rid, (_ev, _box) in items:
            self._bus.publish("approval_answer", request_id=rid, answer=reason)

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
