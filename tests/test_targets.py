import pytest

from openagi_desktop import targets as targets_mod
from openagi_desktop.capture import ScreenMap
from openagi_desktop.targets import Observation, ObservationStore, TargetError, resolve
from openagi_desktop.uia import Element
from openagi_desktop.windows import WindowInfo


def _setup(monkeypatch, rect=(0, 0, 800, 600), at=None):
    w = WindowInfo(5, "Doc", "notepad.exe", 9, (0, 0, 800, 600), False, 0)
    e = Element(3, "Save", "Button", (10, 10, 50, 30), frozenset(), False, True, 5)
    st = ObservationStore()
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {3: e}, w, 0))
    monkeypatch.setattr(targets_mod, "current_rect", lambda hwnd: rect)
    monkeypatch.setattr(targets_mod, "window_at", lambda x, y: w if at is None else at)
    return st, w, e


def test_resolve_coordinate_uses_last_map():
    st = ObservationStore()
    st.set(Observation(ScreenMap((100, 0), 2.0, (800, 600)), {}, None, 0))
    assert resolve({"x": 10, "y": 5}, st).point == (120, 10)


def test_stale_id_refused(monkeypatch):
    st, _, _ = _setup(monkeypatch, rect=(40, 0, 840, 600))  # window moved
    with pytest.raises(TargetError) as ei:
        resolve(3, st)
    assert ei.value.code == "stale_target"


def test_window_closed_is_stale(monkeypatch):
    st, _, _ = _setup(monkeypatch, rect=None)
    with pytest.raises(TargetError) as ei:
        resolve(3, st)
    assert ei.value.code == "stale_target"


def test_covered_by_other_window_is_stale(monkeypatch):
    other = WindowInfo(6, "Other", "x.exe", 1, (0, 0, 800, 600), False, 0)
    st, _, _ = _setup(monkeypatch, at=other)
    with pytest.raises(TargetError) as ei:
        resolve("[3]", st)
    assert ei.value.code == "stale_target"


def test_valid_id_resolves_to_center(monkeypatch):
    st, w, e = _setup(monkeypatch)
    r = resolve(3, st)
    assert r.point == (30, 20) and r.element == e and r.window == w
    assert resolve("[3]", st).point == (30, 20)


def test_unknown_id_is_stale(monkeypatch):
    st, _, _ = _setup(monkeypatch)
    with pytest.raises(TargetError) as ei:
        resolve(99, st)
    assert ei.value.code == "stale_target"


def test_bad_target(monkeypatch):
    st, _, _ = _setup(monkeypatch)
    for bad in ("abc", {"x": 1}, 1.5, None, True):
        with pytest.raises(TargetError) as ei:
            resolve(bad, st)
        assert ei.value.code == "bad_target"


def test_no_observation():
    with pytest.raises(TargetError) as ei:
        resolve(1, ObservationStore())
    assert ei.value.code == "no_observation"
    with pytest.raises(TargetError) as ei:
        resolve({"x": 1, "y": 1}, ObservationStore())
    assert ei.value.code == "no_observation"
