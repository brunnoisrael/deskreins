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


# --- review fixes -----------------------------------------------------------

def test_stop_survives_release_all_failure(monkeypatch):
    def boom():
        raise OSError("sendinput failed")
    monkeypatch.setattr(control_mod, "release_all", boom)
    bus = EventBus()
    q = bus.subscribe()
    c = ControlState(bus)
    c.stop()
    assert c.state is RunState.STOPPED
    assert [e.data["run"] for e in _kinds(q)] == ["stopped"]


def test_hotkey_stop_does_not_run_release_on_calling_thread(monkeypatch):
    seen = []
    done = threading.Event()

    def rel():
        seen.append(threading.current_thread())
        done.set()
    monkeypatch.setattr(control_mod, "release_all", rel)
    c = ControlState(EventBus())
    c.on_hotkey()
    assert c.state is RunState.STOPPED
    assert done.wait(2) and seen[0] is not threading.current_thread()


def test_hotkey_registrations_ctrl_pause_adds_cancel():
    regs = control_mod.hotkey_registrations("ctrl+alt+pause")
    mods = control_mod.MOD_CONTROL | control_mod.MOD_ALT
    assert regs == [(mods, 0x13), (mods, 0x03)]
    assert control_mod.hotkey_registrations("alt+pause") == [(control_mod.MOD_ALT, 0x13)]
    assert control_mod.hotkey_registrations("ctrl+alt+s") == [(mods, ord("S"))]


def test_state_events_have_increasing_seq(monkeypatch):
    monkeypatch.setattr(control_mod, "release_all", lambda: None)
    bus = EventBus()
    q = bus.subscribe()
    c = ControlState(bus)
    c.stop()
    c.resume()
    c.stop()
    seqs = [e.data["seq"] for e in _kinds(q)]
    assert seqs == sorted(seqs) and len(set(seqs)) == 3


def test_auto_resume_publishes_without_reads():
    bus = EventBus()
    q = bus.subscribe()
    c = ControlState(bus, resume_after_s=0.1)
    with c.acting():
        c.user_input()
    assert q.get(timeout=1).data["run"] == "paused_user"
    assert q.get(timeout=2).data["run"] == "running"


def test_resume_cancels_timer(monkeypatch):
    c = ControlState(EventBus(), resume_after_s=0.1)
    with c.acting():
        c.user_input()
    c.resume()
    assert c._timer is None


def test_start_hooks_restarts_dead_thread(monkeypatch):
    c = ControlState(EventBus())
    spawned = []

    def fake_spawn(regs, ready, err):
        t = threading.Thread(target=lambda: None)
        t.start()
        t.join()  # immediately dead
        spawned.append(regs)
        ready.set()
        return t
    monkeypatch.setattr(c, "_spawn_hook_thread", fake_spawn)
    c.start_hooks("ctrl+alt+pause")
    assert c._hook_thread is not None and not c._hook_thread.is_alive()
    c.start_hooks("ctrl+alt+pause")  # dead thread -> restarted, not skipped
    assert len(spawned) == 2


def test_start_hooks_raises_if_not_ready(monkeypatch):
    import pytest
    c = ControlState(EventBus())
    monkeypatch.setattr(c, "_spawn_hook_thread",
                        lambda regs, ready, err: threading.Thread(target=lambda: None))

    class NeverReady(threading.Event):
        def wait(self, timeout=None):
            return False
    monkeypatch.setattr(control_mod.threading, "Event", NeverReady)
    with pytest.raises(RuntimeError):
        c.start_hooks()
    assert c._hook_thread is None


def test_many_user_inputs_create_one_timer(monkeypatch):
    created = []
    real = threading.Timer

    class CountingTimer(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            created.append(self)
    monkeypatch.setattr(control_mod.threading, "Timer", CountingTimer)
    c = ControlState(EventBus(), resume_after_s=30)
    with c.acting():
        c.user_input()
        for _ in range(100):
            c.user_input()
    assert len(created) == 1
    c.resume()


def test_stale_timer_callback_does_not_orphan_new_timer():
    c = ControlState(EventBus(), resume_after_s=30)
    with c.acting():
        c.user_input()
    current = c._timer
    c._on_timer(threading.Timer(1, lambda: None))  # stale token
    assert c._timer is current
    c.resume()


def test_hooks_running_false_without_hooks():
    assert ControlState(EventBus()).hooks_running is False
