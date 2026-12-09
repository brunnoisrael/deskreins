from openagi_desktop.events import Event
from openagi_desktop.overlay.state import OverlayModel


def test_model_trail_and_idle():
    m = OverlayModel()
    t0 = 100.0
    for i in range(7):
        m.apply(Event("action_done", {"tool": "click", "ok": i % 2 == 0, "summary": f"c{i}"}, t0 + i))
    assert len(m.trail) == 5 and m.trail[-1] == ("c6", True)
    assert m.visible(t0 + 6 + 3.9) and not m.visible(t0 + 6 + 4.1)


def test_model_stays_visible_when_stopped_or_approval():
    m = OverlayModel()
    m.apply(Event("state", {"state": "stopped"}, 0.0))
    assert m.visible(999.0)
    m = OverlayModel()
    m.apply(Event("approval_request", {"request_id": "r1", "exe": "paint.exe"}, 0.0))
    assert m.visible(999.0) and m.pending_approval == ("r1", "paint.exe")


def test_model_hidden_when_other_agent_holds_lease():
    m = OverlayModel()
    m.apply(Event("intent", {"tool": "click", "why": "save"}, 10.0))
    assert m.visible(11.0)
    m.apply(Event("state", {"lease_busy": "other-agent"}, 11.0))
    assert not m.visible(11.5)
    # Pending approval still shows so the user can respond
    m.apply(Event("approval_request", {"request_id": "r2", "exe": "calc.exe"}, 12.0))
    assert m.visible(12.5)
    m.apply(Event("approval_answer", {"request_id": "r2", "choice": "once"}, 13.0))
    assert not m.visible(13.5)
    m.apply(Event("state", {"lease": None}, 14.0))
    assert m.visible(14.5)
