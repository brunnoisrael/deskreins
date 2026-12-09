import threading
import time

from openagi_desktop.events import EventBus
from openagi_desktop.safety import control as control_mod
from openagi_desktop.safety.control import ControlState, RunState


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def advance(self, s):
        self.t += s


def _kinds(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait())
    return out


def test_pause_then_auto_resume():
    clock = FakeClock()
    c = ControlState(EventBus(), resume_after_s=3.0, clock=clock)
    with c.acting():
        c.user_input()
    assert c.state is RunState.PAUSED_USER
    clock.advance(3.1)
    assert c.gate(timeout_s=0.5) is RunState.RUNNING


def test_gate_blocks_while_paused_then_times_out():
    clock = FakeClock()
    c = ControlState(EventBus(), clock=clock)
    with c.acting():
        c.user_input()
    clock.advance(1.0)
    t0 = time.monotonic()
    assert c.gate(timeout_s=0.2) is RunState.PAUSED_USER
    assert time.monotonic() - t0 >= 0.15


def test_further_input_extends_pause():
    clock = FakeClock()
    c = ControlState(EventBus(), clock=clock)
    with c.acting():
        c.user_input()
    clock.advance(2.0)
    c.user_input()  # paused: refreshes even though no action is in flight
    clock.advance(2.0)
    assert c.state is RunState.PAUSED_USER
    clock.advance(1.1)
    assert c.state is RunState.RUNNING


def test_input_outside_action_ignored():
    c = ControlState(EventBus())
    c.user_input()
    assert c.state is RunState.RUNNING


def test_stop_requires_user_resume(monkeypatch):
    called = []
    monkeypatch.setattr(control_mod, "release_all", lambda: called.append(1))
    c = ControlState(EventBus())
    c.stop()
    assert c.gate(timeout_s=0.1) is RunState.STOPPED and called
    c.resume()
    assert c.gate(timeout_s=0.1) is RunState.RUNNING


def test_stopped_ignores_user_input_and_does_not_auto_resume():
    clock = FakeClock()
    c = ControlState(EventBus(), clock=clock)
    c.stop()
    with c.acting():
        c.user_input()
    clock.advance(10)
    assert c.state is RunState.STOPPED


def test_state_events_published(monkeypatch):
    monkeypatch.setattr(control_mod, "release_all", lambda: None)
    bus = EventBus()
    q = bus.subscribe()
    c = ControlState(bus)
    c.stop()
    c.resume()
    evs = _kinds(q)
    assert [e.kind for e in evs] == ["state", "state"]
    assert evs[0].data["run"] == "stopped" and evs[1].data["run"] == "running"


def test_hotkey_toggles(monkeypatch):
    monkeypatch.setattr(control_mod, "release_all", lambda: None)
    c = ControlState(EventBus())
    c.on_hotkey()
    assert c.state is RunState.STOPPED
    c.on_hotkey()
    assert c.state is RunState.RUNNING


def test_injected_input_ignored_physical_pauses():
    c = ControlState(EventBus())
    with c.acting():
        c.on_mouse_event(control_mod.LLMHF_INJECTED)
        c.on_key_event(control_mod.LLKHF_INJECTED)
        assert c.state is RunState.RUNNING
        c.on_mouse_event(0)
    assert c.state is RunState.PAUSED_USER


def test_physical_key_pauses():
    c = ControlState(EventBus())
    with c.acting():
        c.on_key_event(0)
    assert c.state is RunState.PAUSED_USER


def test_parse_hotkey_default():
    mods, vk = control_mod.parse_hotkey("ctrl+alt+pause")
    assert mods == control_mod.MOD_CONTROL | control_mod.MOD_ALT and vk == 0x13


def test_gate_unblocks_on_resume_from_other_thread(monkeypatch):
    monkeypatch.setattr(control_mod, "release_all", lambda: None)
    c = ControlState(EventBus())
    c.stop()
    threading.Timer(0.1, c.resume).start()
    assert c.gate(timeout_s=0.1) is RunState.STOPPED  # gate does not wait on STOPPED
    time.sleep(0.2)
    assert c.gate(timeout_s=0.1) is RunState.RUNNING
