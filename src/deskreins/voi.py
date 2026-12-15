"""Value-of-Information observation gating and uncertainty-sized zoom crops (B4)."""
from __future__ import annotations

from .uia import Element
from .windows import Rect


def should_attach_screenshot(
    success_prob: float,
    *,
    cost_screenshot: float = 0.02,
    cost_missed_failure: float = 0.25,
) -> bool:
    """Attach a post-action screenshot only when expected value of information is positive.

    Rule: p * cost(screenshot) < (1 - p) * cost(missed_failure).
    """
    p = max(0.0, min(1.0, success_prob))
    return p * cost_screenshot < (1.0 - p) * cost_missed_failure


def uncertainty_zoom_box(
    candidates: list[tuple[Element, float]],
    *,
    padding: int = 24,
    bounds: Rect | None = None,
) -> Rect | None:
    """Bounding box enclosing the conformal prediction set candidates (UI-Zoomer style)."""
    if not candidates:
        return None
    l = min(e.rect[0] for e, _ in candidates) - padding
    t = min(e.rect[1] for e, _ in candidates) - padding
    r = max(e.rect[2] for e, _ in candidates) + padding
    b = max(e.rect[3] for e, _ in candidates) + padding
    if bounds is not None:
        l = max(bounds[0], l)
        t = max(bounds[1], t)
        r = min(bounds[2], r)
        b = min(bounds[3], b)
    if r <= l or b <= t:
        return None
    return (l, t, r, b)
