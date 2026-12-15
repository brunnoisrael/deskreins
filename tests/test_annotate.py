from PIL import Image

from deskreins.annotate import annotate
from deskreins.capture import ScreenMap
from deskreins.uia import Element


def test_annotate_draws_label_pixels():
    img = Image.new("RGB", (200, 200), "white")
    out = annotate(img, [Element(7, "x", "Button", (20, 20, 120, 80), frozenset(), False, True, 1)],
                   ScreenMap((0, 0), 1.0, (200, 200)))
    assert out.getpixel((20, 50)) != (255, 255, 255)  # box edge drawn
    assert img.getpixel((20, 50)) == (255, 255, 255)  # input untouched


def test_annotate_skips_out_of_image_element():
    img = Image.new("RGB", (100, 100), "white")
    e = Element(3, "o", "Button", (150, 20, 190, 60), frozenset(), False, True, 1)
    out = annotate(img, [e], ScreenMap((0, 0), 1.0, (100, 100)))
    assert out.tobytes() == img.tobytes()
