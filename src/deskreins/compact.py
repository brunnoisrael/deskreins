"""Compact observations: UIA tree pruning, MDL-gated delta mode, and image deduplication."""
from __future__ import annotations

import hashlib

from PIL import Image

from .capture import ScreenMap
from .uia import Element, center_in_image, summarize
from .windows import WindowInfo

_MDL_RATIO = 0.50


def prune_elements(elements: list[Element]) -> list[Element]:
    """Drop unnamed, pattern-less decorative elements to save LLM context tokens."""
    out: list[Element] = []
    for e in elements:
        if e.patterns or e.name.strip() or e.is_password:
            out.append(e)
    return out


def image_digest(image: Image.Image) -> str:
    """Fast content hash of an image to avoid re-sending identical screenshots."""
    thumb = image.convert("L").resize((160, 160))
    return hashlib.sha256(thumb.tobytes()).hexdigest()


def format_delta(
    prev_elements: list[Element],
    curr_elements: list[Element],
    window: WindowInfo,
    shot_map: ScreenMap,
    *,
    prev_gen: int,
    partial: str | None = None,
) -> str | None:
    """Return a compact delta summary if it is < 50% the size of the full summary (MDL rule).

    Returns None when the full summary is shorter or comparable.
    """
    full = summarize(curr_elements, window, shot_map, partial=partial)

    def sig(e: Element) -> tuple[str, str, tuple[int, int, int, int]]:
        return (e.role, e.name.strip(), e.rect)

    prev_sigs = {sig(e) for e in prev_elements}
    curr_sigs = {sig(e) for e in curr_elements}
    added = [e for e in curr_elements if sig(e) not in prev_sigs]
    removed = [e for e in prev_elements if sig(e) not in curr_sigs]

    lines = [f'delta from obs={prev_gen} in "{window.title[:60]}" ({window.exe})']
    if not added and not removed:
        lines.append("ui: unchanged")
    else:
        for e in added:
            pos = center_in_image(e, shot_map)
            if pos is None:
                continue
            pats = ",".join(sorted(e.patterns))
            lines.append(f'+ [{e.id}] {e.role} "{e.name[:60]}" @({pos[0]},{pos[1]}) {{{pats}}}')
        for e in removed[:20]:
            lines.append(f'- {e.role} "{e.name[:60]}"')
        if len(removed) > 20:
            lines.append(f"- ... and {len(removed) - 20} more removed")

    delta_text = "\n".join(lines)
    if len(delta_text) < _MDL_RATIO * len(full):
        return delta_text
    return None
