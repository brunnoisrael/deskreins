from __future__ import annotations

from deskreins.graph import TransitionGraph, screen_fingerprint
from deskreins.loopguard import LoopGuard, StepRecord
from deskreins.uia import Element
from deskreins.uia_events import UiaEventCounter, wait_quiescence
from deskreins.voi import should_attach_screenshot, uncertainty_zoom_box


def test_screen_fingerprint_and_transition_graph():
    e1 = Element(1, "Settings", "Button", (10, 10, 90, 40), frozenset({"invoke"}), False, True, 1)
    e2 = Element(2, "Settings", "Button", (20, 20, 100, 50), frozenset({"invoke"}), False, True, 1)
    # Structural fingerprint ignores volatile rects
    assert screen_fingerprint([e1], "explorer.exe") == screen_fingerprint([e2], "explorer.exe")

    g = TransitionGraph()
    g.record("settings.exe", "home", "click:System", "system")
    g.record("settings.exe", "system", "click:About", "about")
    assert g.predict("settings.exe", "home", "click:System") == {"system": 1.0}
    assert g.transition_entropy("settings.exe", "home", "click:System") == 0.0
    path = g.shortest_path("settings.exe", "home", "about")
    assert path == [("click:System", "system"), ("click:About", "about")]


def test_voi_and_uncertainty_zoom():
    assert should_attach_screenshot(0.50) is True
    assert should_attach_screenshot(0.99) is False

    e1 = Element(1, "A", "Button", (100, 100, 140, 130), frozenset({"invoke"}), False, True, 1)
    e2 = Element(2, "B", "Button", (160, 120, 200, 150), frozenset({"invoke"}), False, True, 1)
    box = uncertainty_zoom_box([(e1, 0.5), (e2, 0.5)], padding=10, bounds=(0, 0, 800, 600))
    assert box == (90, 90, 210, 160)


def test_loop_guard_detects_period2_and_cusum():
    lg = LoopGuard(repeat_limit=3)
    assert lg.record(StepRecord("click", "1", "ok", "s1", "s2")) is None
    assert lg.record(StepRecord("click", "2", "ok", "s2", "s1")) is None
    assert lg.record(StepRecord("click", "1", "ok", "s1", "s2")) is None
    h = lg.record(StepRecord("click", "2", "ok", "s2", "s1"))
    assert h is not None and "period-2" in h


def test_uia_event_quiescence():
    ev = UiaEventCounter()
    ev.bump()
    assert ev.count == 1
    slept = []
    waited, settled = wait_quiescence(
        None, lambda: False, lambda s: slept.append(s),
        min_s=0.1, step_s=0.1, nochange_s=0.2, max_s=0.5,
    )
    assert settled and waited >= 0.2
