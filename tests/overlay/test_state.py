from deskreins.events import Event
from deskreins.overlay.state import ACTIVE_S, SESSION_HOLD_S, OverlayModel


def test_model_trail_and_idle():
    m = OverlayModel()
    t0 = 100.0
    for i in range(7):
        m.apply(Event("action_done", {"tool": "click", "ok": i % 2 == 0, "summary": f"c{i}"}, t0 + i))
    assert len(m.trail) == 5 and m.trail[-1] == ("c6", True)
    # stays up while the model thinks between steps, then fades after the session idles
    assert m.visible(t0 + 6 + 60) and not m.visible(t0 + 6 + SESSION_HOLD_S + 0.1)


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


def test_model_follows_control_run_state():
    # ControlState publishes state{run=...}; the model must track it.
    m = OverlayModel()
    m.apply(Event("state", {"run": "stopped", "seq": 1}, 1.0))
    assert m.state == "stopped" and m.visible(999.0)
    m.apply(Event("state", {"run": "running", "seq": 2}, 2.0))
    assert m.state == "idle" and not m.visible(999.0)
    m.apply(Event("state", {"run": "paused_user", "seq": 3}, 3.0))
    assert m.state == "paused" and m.visible(999.0)
    m.apply(Event("state", {"run": "running", "seq": 4}, 4.0))
    assert m.state == "idle"


def test_model_running_does_not_clobber_acting():
    m = OverlayModel()
    m.apply(Event("action_started", {"tool": "click"}, 1.0))
    m.apply(Event("state", {"run": "running", "seq": 1}, 1.1))
    assert m.state == "acting"


def test_blocked_is_shown_then_hides_after_idle():
    m = OverlayModel()
    m.apply(Event("blocked", {"tool": "click", "reason": "stale_target"}, 10.0))
    assert m.state == "blocked" and m.notice == "stale_target"
    assert m.visible(13.9) and not m.visible(10.0 + SESSION_HOLD_S + 0.1)
    m.apply(Event("intent", {"tool": "observe", "why": "look again"}, 20.0))
    assert m.notice == ""


def test_approval_timeout_clears_pending():
    m = OverlayModel()
    m.apply(Event("approval_request", {"request_id": "r1", "exe": "paint.exe"}, 0.0))
    m.apply(Event("approval_answer", {"request_id": "r1", "answer": "timeout"}, 30.0))
    assert m.pending_approval is None and not m.visible(30.0 + SESSION_HOLD_S + 1)


def test_stop_resume_button_never_resumes_a_takeover_pause():
    from deskreins.overlay.controller import stop_resume_action
    from deskreins.safety.control import RunState
    # Pressing "Parar" mid-action: the press itself sets PAUSED_USER first.
    assert stop_resume_action(RunState.PAUSED_USER, "acting") == "stop"
    assert stop_resume_action(RunState.PAUSED_USER, "paused") == "stop"
    assert stop_resume_action(RunState.RUNNING, "idle") == "stop"
    # "Retomar" shown and really stopped -> resume
    assert stop_resume_action(RunState.STOPPED, "stopped") == "resume"
    # Label still said "Parar" (model lagging) but already stopped -> stay stopped
    assert stop_resume_action(RunState.STOPPED, "acting") is None


def test_overlay_dodge_holds_for_a_while():
    m = OverlayModel()
    m.apply(Event("overlay_dodge", {}, 100.0))
    assert m.dodge_until > 110.0


def test_activity_labels():
    m = OverlayModel()
    m.apply(Event("observation", {}, 10.0))
    assert m.activity(11.0) == "observing"
    m.apply(Event("action_started", {"tool": "click"}, 12.0))
    assert m.activity(12.5) == "acting"
    assert m.activity(12.0 + ACTIVE_S + 1) == "thinking" and m.visible(12.0 + ACTIVE_S + 1)
    m.apply(Event("blocked", {"reason": "x"}, 20.0))
    assert m.activity(21.0) == "refused"
    m.apply(Event("approval_request", {"request_id": "r", "prompt": "ok?"}, 22.0))
    assert m.activity(23.0) == "approval"
    m.apply(Event("state", {"run": "paused_user"}, 24.0))
    assert m.activity(25.0) == "approval"  # moving mouse to answer keeps approval visible
    m.apply(Event("state", {"run": "stopped"}, 26.0))
    assert m.activity(27.0) == "stopped"


def test_retry_codes_do_not_alarm_and_trail_uses_why():
    m = OverlayModel()
    m.apply(Event("blocked", {"reason": "stale_target: observe again"}, 10.0))
    assert m.activity(10.5) != "refused"
    m.apply(Event("blocked", {"reason": "denied: app is in denied_apps"}, 11.0))
    assert m.activity(11.5) == "refused"
    m.apply(Event("action_done", {"tool": "click", "ok": True, "summary": "ok: left click",
                                   "why": "Open the File menu"}, 12.0))
    assert m.trail[-1] == ("Open the File menu", True)


def test_animator_never_blinks_between_steps():
    from deskreins.overlay.controller import Animator
    m = OverlayModel()
    a = Animator()
    m.apply(Event("intent", {"tool": "click", "why": "x"}, 100.0))
    t, dt = 100.0, 1 / 60
    seen_min = 1.0
    for _ in range(int(70 / dt)):  # 70 s of a slow model thinking, no events
        t += dt
        a.step(m, t, dt)
        if t > 100.6:
            seen_min = min(seen_min, a.presence)
    assert seen_min == 1.0  # fully shown the whole time, never dipped
    for _ in range(int((SESSION_HOLD_S - 70 + 2) / dt)):
        t += dt
        a.step(m, t, dt)
    assert a.presence == 0.0  # session over: faded out


def test_animator_tints_smoothly_when_stopped():
    from deskreins.overlay.controller import Animator
    m = OverlayModel()
    a = Animator()
    m.apply(Event("intent", {"tool": "click", "why": "x"}, 0.0))
    a.step(m, 0.1, 0.1)
    m.apply(Event("state", {"run": "stopped"}, 0.2))
    mixes = []
    for i in range(1, 60):
        a.step(m, 0.2 + i / 60, 1 / 60)
        mixes.append(a.tone_mix)
    assert all(b >= a_ for a_, b in zip(mixes, mixes[1:], strict=False))  # monotonic glide, no jumps
    assert max(b - a_ for a_, b in zip(mixes, mixes[1:], strict=False)) < 0.06 and mixes[-1] > 0.9
