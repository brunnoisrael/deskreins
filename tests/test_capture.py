import pytest
from PIL import Image

import openagi_desktop.capture as capture_mod
from openagi_desktop.capture import ScreenMap, capture, list_monitors, virtual_rect


def test_screenmap_roundtrip():
    m = ScreenMap(origin=(0, 0), factor=2.0, size=(1280, 720))
    assert m.to_physical(100, 50) == (200, 100) and m.to_image(200, 100) == (100, 50)


def test_screenmap_negative_origin_mixed_dpi():
    # left monitor at x=-1920 (scale 1.0), primary 2560 wide (scale 1.5); virtual width 4480
    m = ScreenMap(origin=(-1920, 0), factor=4480 / 1568, size=(1568, 504))
    x, y = m.to_physical(10, 10)
    assert x < 0 and m.to_image(x, y) == (10, 10)


def test_downscale_respects_max_edge(monkeypatch):
    fake = Image.new("RGB", (5120, 1440))
    monkeypatch.setattr(capture_mod.ImageGrab, "grab", lambda **k: fake)
    shot = capture(region=(0, 0, 5120, 1440), max_edge=1568)
    assert max(shot.image.size) == 1568 and abs(shot.map.factor - 5120 / 1568) < 1e-6
    assert shot.map.size == shot.image.size and shot.map.origin == (0, 0)


def test_no_downscale_when_small(monkeypatch):
    fake = Image.new("RGB", (800, 600))
    monkeypatch.setattr(capture_mod.ImageGrab, "grab", lambda **k: fake)
    shot = capture(region=(-800, 10, 0, 610))
    assert shot.image.size == (800, 600) and shot.map.factor == 1.0
    assert shot.map.origin == (-800, 10)


def test_virtual_rect():
    from openagi_desktop.capture import Monitor

    ms = [Monitor(0, (0, 0, 2560, 1440), 1.5, True), Monitor(1, (-1920, 0, 0, 1080), 1.0, False)]
    assert virtual_rect(ms) == (-1920, 0, 2560, 1440)


@pytest.mark.gui
def test_list_monitors_has_primary():
    assert any(m.primary for m in list_monitors())
