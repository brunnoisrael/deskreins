"""Pure state reducer for the overlay UI (headless-testable, no Qt dependency)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ..events import Event

_STICKY_STATES = frozenset({"paused", "stopped", "blocked"})
_IDLE_HIDE_S = 4.0


@dataclass
class OverlayModel:
    client: str = ""
    state: str = "idle"  # idle|observing|acting|waiting|paused|stopped|blocked
    why: str = ""
    plan: str = ""
    step: int = 0
    target_app: str = ""
    started_at: float | None = None
    trail: deque[tuple[str, bool]] = field(default_factory=lambda: deque(maxlen=5))
    pending_approval: tuple[str, str] | None = None  # (request_id, exe)
    last_activity: float = 0.0
    capturing: bool = False
    lease: str = "released"  # held|released|busy

    def apply(self, ev: Event) -> None:
        k, d = ev.kind, ev.data
        if k == "client":
            self.client = str(d.get("name", ""))
        elif k == "intent":
            self.why = str(d.get("why", ""))
            self.capturing = False
            self.last_activity = ev.ts
            if self.started_at is None:
                self.started_at = ev.ts
        elif k == "plan":
            self.plan = str(d.get("plan", ""))
            self.step = int(d["step"]) if "step" in d else self.step + 1
            self.last_activity = ev.ts
        elif k == "observation":
            self.state = "observing"
            self.capturing = True
            self.last_activity = ev.ts
        elif k == "action_started":
            self.state = "acting"
            self.capturing = False
            if d.get("app"):
                self.target_app = str(d["app"])
            self.last_activity = ev.ts
        elif k == "action_done":
            summary = str(d.get("summary") or d.get("tool") or "")
            self.trail.append((summary, bool(d.get("ok", True))))
            self.capturing = False
            self.last_activity = ev.ts
            if self.state == "acting":
                self.state = "idle"
        elif k == "blocked":
            self.state = "blocked"
            self.why = str(d.get("reason") or self.why)
            self.capturing = False
            self.last_activity = ev.ts
        elif k == "approval_request":
            self.pending_approval = (str(d["request_id"]), str(d["exe"]))
            self.state = "waiting"
            self.last_activity = ev.ts
        elif k == "approval_answer":
            self.pending_approval = None
            if self.state == "waiting":
                self.state = "idle"
            self.last_activity = ev.ts
        elif k == "state":
            if "state" in d:
                self.state = str(d["state"])
                self.last_activity = ev.ts
            if d.get("lease_busy"):
                self.lease = "busy"
            if "lease" in d:
                val = d["lease"]
                if val in ("held", "released", "busy"):
                    self.lease = val
                elif val is None:
                    self.lease = "released"
                else:
                    self.lease = "held"

    def visible(self, now: float) -> bool:
        if self.lease == "busy" and self.pending_approval is None:
            return False
        if self.state in _STICKY_STATES or self.pending_approval is not None:
            return True
        return self.last_activity > 0.0 and (now - self.last_activity) <= _IDLE_HIDE_S
