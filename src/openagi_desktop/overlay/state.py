"""Pure state reducer for the overlay UI (headless-testable, no Qt dependency)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from ..events import Event

# "blocked" is not sticky: a refusal shows its notice, then hides after idle like any
# other activity (otherwise one refused call would pin the overlay on screen).
_STICKY_STATES = frozenset({"paused", "stopped"})
# ControlState publishes state{run=...}; map it to the overlay state names.
_RUN_TO_STATE = {"stopped": "stopped", "paused_user": "paused"}
# Between two tool calls the model may think for a minute: the overlay stays up (showing
# "pensando") for the whole session instead of blinking off and on at every step.
ACTIVE_S = 4.0  # an action this recent means the agent is working right now
SESSION_HOLD_S = 90.0  # idle this long ends the session: the overlay fades out
_DODGE_HOLD_S = 15.0
# Refusals the agent simply adjusts to and retries: not worth alarming the user.
_RETRY_CODES = frozenset({"stale_target", "bad_target", "bad_args", "bad_keys", "not_found",
                          "timeout", "paused", "no_observation", "busy"})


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
    pending_approval: tuple[str, str] | None = None  # (request_id, prompt)
    last_activity: float = 0.0
    capturing: bool = False
    lease: str = "released"  # held|released|busy
    notice: str = ""  # highlighted warning, e.g. the reason an action was refused
    dodge_until: float = 0.0  # bubble sits in the opposite corner until this time

    def apply(self, ev: Event) -> None:
        k, d = ev.kind, ev.data
        if k == "client":
            self.client = str(d.get("name", ""))
        elif k == "intent":
            self.why = str(d.get("why", ""))
            self.notice = ""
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
            # the agent's own one-line "why" reads better than the raw tool result
            summary = str(d.get("why") or d.get("summary") or d.get("tool") or "").strip()
            self.trail.append((summary, bool(d.get("ok", True))))
            self.capturing = False
            self.last_activity = ev.ts
            if self.state == "acting":
                self.state = "idle"
        elif k == "blocked":
            self.state = "blocked"
            self.notice = str(d.get("reason") or "bloqueado")
            self.capturing = False
            self.last_activity = ev.ts
        elif k == "overlay_dodge":
            self.dodge_until = ev.ts + _DODGE_HOLD_S
        elif k == "approval_request":
            self.pending_approval = (str(d["request_id"]), str(d.get("prompt") or d.get("exe", "")))
            self.state = "waiting"
            self.last_activity = ev.ts
        elif k == "approval_answer":
            self.pending_approval = None
            if self.state == "waiting":
                self.state = "idle"
            self.last_activity = ev.ts
        elif k == "state":
            if "run" in d:
                run = str(d["run"])
                if run in _RUN_TO_STATE:
                    self.state = _RUN_TO_STATE[run]
                elif self.state in _STICKY_STATES:
                    self.state = "idle"
                self.last_activity = ev.ts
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
        return self.last_activity > 0.0 and (now - self.last_activity) <= SESSION_HOLD_S

    def activity(self, now: float) -> str:
        """What the overlay says the agent is doing: stopped, paused, approval, refused,
        observing, acting or thinking (between steps)."""
        if self.state == "stopped":
            return "stopped"
        if self.state == "paused":
            return "paused"
        if self.pending_approval is not None:
            return "approval"
        if self.notice and self.notice.split(":", 1)[0].strip() not in _RETRY_CODES:
            return "refused"
        if self.last_activity > 0.0 and now - self.last_activity <= ACTIVE_S:
            return "observing" if self.state == "observing" else "acting"
        return "thinking"
