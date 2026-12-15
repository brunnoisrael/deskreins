"""Bayesian + Mondrian conformal target resolver fusing UIA, OCR and spatial evidence."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Protocol

from .uia import Element

_INTERACTIVE = frozenset({"invoke", "toggle", "select", "expand", "value"})


@dataclass(frozen=True)
class ResolutionResult:
    chosen: Element | None
    prediction_set: list[tuple[Element, float]]  # (element, posterior_prob) sorted desc
    margin: float  # p_1 - p_2 (1.0 when only 1 candidate)
    entropy: float  # Shannon entropy in nats
    ambiguous: bool


def _name_similarity(query: str, name: str) -> float:
    q = " ".join(query.lower().split())
    n = " ".join(name.lower().split())
    if not q or not n:
        return 0.05
    if q == n:
        return 1.0
    if n.startswith(q) or q.startswith(n):
        return 0.80
    if q in n or n in q:
        return 0.65
    q_toks, n_toks = set(q.split()), set(n.split())
    overlap = len(q_toks & n_toks) / max(1, len(q_toks | n_toks))
    return max(0.05, 0.55 * overlap)


def _spatial_likelihood(e: Element, point: tuple[int, int] | None, sigma_px: float = 80.0) -> float:
    if point is None:
        return 1.0
    cx = (e.rect[0] + e.rect[2]) / 2.0
    cy = (e.rect[1] + e.rect[3]) / 2.0
    d2 = (cx - point[0]) ** 2 + (cy - point[1]) ** 2
    return max(1e-4, math.exp(-d2 / (2.0 * sigma_px * sigma_px)))


class ConformalResolver:
    """Fuses UIA, OCR, and spatial cues under a calibrated posterior with conformal abstention."""

    def __init__(
        self,
        *,
        alpha: float = 0.10,
        conservative_min_prob: float = 0.60,
        conservative_min_margin: float = 0.15,
        min_calib_samples: int = 30,
    ) -> None:
        self.alpha = alpha
        self.conservative_min_prob = conservative_min_prob
        self.conservative_min_margin = conservative_min_margin
        self.min_calib_samples = min_calib_samples
        self._calib_scores: dict[str, list[float]] = {}  # exe -> [1 - p_true]

    def calibrate(self, exe: str, scores: list[float], *, max_per_app: int = 500) -> None:
        """Record Mondrian nonconformity scores (1 - p_true) for `exe` (bounded)."""
        buf = self._calib_scores.setdefault(exe.lower(), [])
        buf.extend(scores)
        if len(buf) > max_per_app:
            del buf[:len(buf) - max_per_app]

    def threshold_for(self, exe: str) -> float:
        """Return the conformal score threshold q_hat (max allowed 1 - p) for `exe`."""
        scores = sorted(self._calib_scores.get(exe.lower(), ()))
        if len(scores) < self.min_calib_samples:
            return 1.0 - self.conservative_min_prob
        n = len(scores)
        idx = min(n - 1, max(0, math.ceil((n + 1) * (1.0 - self.alpha)) - 1))
        return scores[idx]

    def resolve(
        self,
        elements: list[Element],
        *,
        query: str = "",
        point: tuple[int, int] | None = None,
        exe: str = "",
        top_k: int = 5,
    ) -> ResolutionResult:
        if not elements:
            return ResolutionResult(None, [], 0.0, 0.0, True)

        log_scores: list[float] = []
        for e in elements:
            prior = 0.0 if "ocr" not in e.patterns else -0.4
            l_name = math.log(_name_similarity(query, e.name)) if query else 0.0
            l_role = 0.35 if (e.patterns & _INTERACTIVE) else -0.35
            l_enabled = 0.0 if e.enabled else -1.5
            l_space = math.log(_spatial_likelihood(e, point))
            log_scores.append(prior + 2.5 * l_name + l_role + l_enabled + 1.5 * l_space)

        m = max(log_scores)
        exps = [math.exp(s - m) for s in log_scores]
        z = sum(exps)
        probs = [x / z for x in exps]

        ranked = sorted(zip(elements, probs, strict=True), key=lambda x: x[1], reverse=True)
        p1 = ranked[0][1]
        p2 = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = p1 - p2
        entropy = -sum(p * math.log(max(p, 1e-12)) for _, p in ranked)

        q_hat = self.threshold_for(exe)
        min_prob = 1.0 - q_hat
        pred_set = [(e, p) for e, p in ranked[:top_k] if (1.0 - p) <= q_hat]
        if not pred_set:
            pred_set = ranked[:min(top_k, len(ranked))]

        ambiguous = (p1 < min_prob) or (len(ranked) > 1 and margin < self.conservative_min_margin)
        chosen = None if ambiguous else ranked[0][0]
        return ResolutionResult(
            chosen=chosen,
            prediction_set=pred_set,
            margin=round(margin, 4),
            entropy=round(entropy, 4),
            ambiguous=ambiguous,
        )


class LocalGrounder(Protocol):
    """Optional local visual grounder seam (B6) for regions with neither UIA nor OCR."""

    def predict(self, image: Any, query: str) -> tuple[int, int, float] | None:
        """Return (x, y, confidence) in image coords, or None if unavailable."""
        ...
