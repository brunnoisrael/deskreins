import pytest

from deskreins import targets as targets_mod
from deskreins.capture import ScreenMap
from deskreins.targets import Observation, ObservationStore, TargetError, resolve
from deskreins.uia import Element
from deskreins.windows import WindowInfo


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


def test_gen_assigned_monotonic_and_expected_gen(monkeypatch):
    st, w, e = _setup(monkeypatch)
    g1 = st.last().gen
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {3: e}, w, 1))
    g2 = st.last().gen
    assert g2 > g1
    assert resolve(3, st, expected_gen=g2).point == (30, 20)
    assert resolve(3, st).point == (30, 20)  # None -> latest
    # The element is in both observations: the outdated id is mapped, with a note.
    r = resolve(3, st, expected_gen=g1)
    assert r.point == (30, 20) and f"obs={g1} was outdated" in r.note
    # Gone from the latest observation, or ambiguous there: refused.
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {}, w, 1))
    with pytest.raises(TargetError) as ei:
        resolve(3, st, expected_gen=g1)
    assert ei.value.code == "stale_target"
    twin = Element(9, e.name, e.role, e.rect, e.patterns, False, True, e.hwnd)
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {3: e, 9: twin}, w, 1))
    with pytest.raises(TargetError):
        resolve(3, st, expected_gen=g1)


def test_coordinate_bounds():
    st = ObservationStore()
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {}, None, 0))
    assert resolve({"x": 799, "y": 599}, st).point == (799, 599)
    for bad in ({"x": -1, "y": 0}, {"x": 800, "y": 0}, {"x": 0, "y": 600},
                {"x": float("nan"), "y": 0}, {"x": 0, "y": float("inf")}):
        with pytest.raises(TargetError) as ei:
            resolve(bad, st)
        assert ei.value.code == "bad_target"


def test_popup_of_same_app_is_not_covering(monkeypatch):
    # Edge's downloads flyout / Explorer's extra windows: other hwnd, same process.
    flyout = WindowInfo(77, "Downloads", "msedge.exe", 9, (0, 0, 300, 300), False, 0)
    st, _, _ = _setup(monkeypatch, at=flyout)
    assert resolve(3, st).point == (30, 20)


def test_own_overlay_is_left_to_the_server(monkeypatch):
    import os
    overlay = WindowInfo(88, "", "python.exe", os.getpid(), (0, 0, 300, 300), False, 0)
    st, _, _ = _setup(monkeypatch, at=overlay)
    assert resolve(3, st).point == (30, 20)


def test_covered_message_names_the_window(monkeypatch):
    other = WindowInfo(6, "Chat", "whatsapp.exe", 1, (0, 0, 800, 600), False, 0)
    st, _, _ = _setup(monkeypatch, at=other)
    with pytest.raises(TargetError) as ei:
        resolve(3, st)
    assert '"Chat" (whatsapp.exe)' in str(ei.value) and "focus_window" in str(ei.value)


def test_lenient_string_targets(monkeypatch):
    st, _, e = _setup(monkeypatch)
    for s in ("x:10,y:5", "10,5", "(10, 5)", "x=10 y=5", "10 5"):
        assert resolve(s, st).point == (10, 5), s
    # element by its visible name (case-insensitive, unique)
    r = resolve("save", st)
    assert r.element == e and r.point == (30, 20)


def test_unknown_name_lists_examples(monkeypatch):
    st, _, _ = _setup(monkeypatch)
    with pytest.raises(TargetError) as ei:
        resolve("Cancela", st)
    assert ei.value.code == "bad_target"
    assert '12' in str(ei.value) and '{"x"' in str(ei.value)


def test_duplicate_name_prefers_the_one_actionable_element(monkeypatch):
    st, w, e = _setup(monkeypatch)
    btn = Element(30, "Não salvar", "Button", (10, 10, 50, 30), frozenset({"invoke"}), False, True, 5)
    lbl = Element(33, "Não salvar", "Text", (12, 12, 48, 28), frozenset(), False, True, 5)
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {30: btn, 33: lbl}, w, 0))
    assert resolve("não salvar", st).element == btn
    twin = Element(31, "Não salvar", "Button", (60, 10, 90, 30), frozenset({"invoke"}), False, True, 5)
    st.set(Observation(ScreenMap((0, 0), 1.0, (800, 600)), {30: btn, 31: twin, 33: lbl}, w, 0))
    with pytest.raises(TargetError) as ei:
        resolve("não salvar", st)
    assert "ids 30, 31" in str(ei.value)
