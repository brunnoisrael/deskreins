# ruff: noqa: F811
from __future__ import annotations

import threading
import time

import pytest
from tests.test_server import app, call, deps  # noqa: F401

from deskreins.events import Event, EventBus
from deskreins.overlay.state import SESSION_HOLD_S, OverlayModel
from deskreins.safety.approval import ApprovalBroker

pytestmark = pytest.mark.anyio


def test_approval_broker_no_overlay_and_cancel_all():
    bus = EventBus()
    q = bus.subscribe()
    b_no = ApprovalBroker(bus, overlay_available=lambda: False)
    assert b_no.ask("Allow?", timeout_s=5.0) == "no_overlay"

    b = ApprovalBroker(bus, overlay_available=lambda: True)
    out: list[str] = []
    th = threading.Thread(target=lambda: out.append(
        b.ask("Allow?", timeout_s=10.0, kind="password", allow_always=False, risk="high")
    ), daemon=True)
    th.start()
    ev = q.get(timeout=2.0)
    assert ev.kind == "approval_request"
    assert ev.data["category"] == "password"
    assert ev.data["allow_always"] is False
    assert ev.data["risk"] == "high"
    assert ev.data["timeout_s"] == 10.0

    b.cancel_all("stopped")
    th.join(timeout=2.0)
    assert out == ["stopped"]


def test_overlay_model_approval_precedence_waiting_and_timeout():
    m = OverlayModel()
    m.apply(Event("intent", {"why": "first"}, ts=10.0))
    m.apply(Event("action_done", {"why": "clicked", "ok": True}, ts=11.0))
    # New intent after SESSION_HOLD_S resets trail/started_at
    t2 = 11.0 + SESSION_HOLD_S + 5.0
    m.apply(Event("intent", {"why": "second"}, ts=t2))
    assert list(m.trail) == [] and m.started_at == t2

    # Approval beats paused
    m.apply(Event("approval_request", {
        "request_id": "r1", "prompt": "Allow?", "timeout_s": 30.0,
        "kind": "password", "allow_always": False, "risk": "high",
    }, ts=t2 + 1.0))
    m.apply(Event("state", {"run": "paused_user"}, ts=t2 + 2.0))
    assert m.activity(t2 + 2.0) == "approval"
    assert m.approval_meta is not None and not m.approval_meta.allow_always

    # Mismatched request_id does not clear pending_approval
    m.apply(Event("approval_answer", {"request_id": "stale", "answer": "deny"}, ts=t2 + 3.0))
    assert m.pending_approval is not None

    # Timeout sets notice and refused activity
    m.apply(Event("approval_answer", {"request_id": "r1", "answer": "timeout"}, ts=t2 + 31.0))
    assert m.pending_approval is None
    assert m.activity(t2 + 31.0) == "refused"

    # Waiting state stays visible
    m.apply(Event("waiting", {"why": "Please confirm in chat"}, ts=t2 + 32.0))
    assert m.visible(t2 + 999.0) and m.activity(t2 + 32.0) == "waiting"

    # Capture-exclusion warning hides during capturing=True
    m.apply(Event("state", {"warning": "overlay visible in screenshots"}, ts=t2 + 33.0))
    m.apply(Event("observation", {}, ts=t2 + 34.0))
    assert not m.visible(t2 + 34.0)


async def test_narrate_waiting_publishes_waiting_event(app, deps):
    q = deps.bus.subscribe()
    res = await call(app, "narrate", {"plan": "Ask user for 2FA code", "waiting": True})
    assert "waiting for user" in res
    kinds = []
    deadline = time.time() + 1.0
    while time.time() < deadline and not q.empty():
        kinds.append(q.get_nowait().kind)
    assert "waiting" in kinds
