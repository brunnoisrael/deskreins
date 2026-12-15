import pytest
from PySide6.QtWidgets import QWidget

from deskreins.overlay.winutil import (
    geometry_physical,
    make_overlay_window,
    set_clickable,
    set_physical_geometry,
)
from deskreins.windows import window_at


@pytest.mark.gui
def test_make_overlay_window_sets_affinity_and_click_through(qapp):
    w = QWidget()
    ok = make_overlay_window(w, clickable=False)
    assert ok is True
    set_physical_geometry(w, 100, 100, 220, 160)
    w.show()
    set_physical_geometry(w, 100, 100, 220, 160)
    qapp.processEvents()
    try:
        assert geometry_physical(w) == (100, 100, 220, 160)
        under = window_at(160, 130)
        assert under is None or under.exe != "python.exe"
        set_clickable(w, True)
        qapp.processEvents()
        set_clickable(w, False)
        qapp.processEvents()
    finally:
        w.close()
