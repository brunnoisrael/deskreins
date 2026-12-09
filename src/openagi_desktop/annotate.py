"""Draw element boxes and id labels on a screenshot."""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from .capture import ScreenMap
from .uia import Element, center_in_image

_COLOR = (255, 0, 80)


def annotate(image: Image.Image, elements: list[Element], shot_map: ScreenMap) -> Image.Image:
    out = image.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    font = ImageFont.load_default()
    w, h = out.size
    for e in elements:
        if center_in_image(e, shot_map) is None:
            continue
        x0, y0 = shot_map.to_image(e.rect[0], e.rect[1])
        x1, y1 = shot_map.to_image(e.rect[2], e.rect[3])
        x0, x1 = max(0, x0), min(w - 1, x1)
        y0, y1 = max(0, y0), min(h - 1, y1)
        if x1 <= x0 or y1 <= y0:
            continue
        d.rectangle([x0, y0, x1, y1], outline=_COLOR, width=2)
        label = str(e.id)
        l, t, r, b = d.textbbox((0, 0), label, font=font)
        tw, th = r - l + 4, b - t + 4
        if tw <= x1 - x0 - 4 and th <= y1 - y0 - 4:
            lx, ly = x0 + 2, y0 + 2
        else:  # does not fit inside: put it just above the box (or below if at top)
            lx, ly = x0, y0 - th if y0 - th >= 0 else min(y1 + 1, h - th)
        d.rectangle([lx, ly, lx + tw, ly + th], fill=_COLOR)
        d.text((lx + 2 - l, ly + 2 - t), label, fill="white", font=font)
    return out
