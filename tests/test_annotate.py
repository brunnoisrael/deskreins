from PIL import Image

from openagi_desktop.annotate import annotate
from openagi_desktop.capture import ScreenMap
from openagi_desktop.uia import Element


def test_annotate_draws_label_pixels():
    img = Image.new("RGB", (200, 200), "white")
    out = annotate(img, [Element(7, "x", "Button", (20, 20, 120, 80), frozenset(), False, True, 1)],
                   ScreenMap((0, 0), 1.0, (200, 200)))
    assert out.getpixel((20, 50)) != (255, 255, 255)  # box edge drawn
    assert img.getpixel((20, 50)) == (255, 255, 255)  # input untouched
