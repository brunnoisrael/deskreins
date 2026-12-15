"""Screen structural fingerprinting and passive Markov transition graph per app (B3).

Computes a stable hash of the UIA tree (stripping volatile positions/values) to
represent abstract screen states, counts observed transitions (s, action) -> s',
detects aliased states by transition entropy, and finds shortest/most-likely paths.
"""
from __future__ import annotations

import hashlib
import heapq
import math
from collections import defaultdict

from .uia import Element


def screen_fingerprint(elements: list[Element], exe: str = "") -> str:
    """Stable structural hash of an app's UIA tree without volatile rects or values."""
    tokens = sorted(
        f"{e.role}|{' '.join(e.name.split())[:60]}|{','.join(sorted(e.patterns))}"
        for e in elements
    )
    payload = f"{exe.lower()}::" + ";".join(tokens)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class TransitionGraph:
    """Empirical Markov model P(s' | s, a) built passively from observed actions."""

    def __init__(self, *, max_edges: int = 2000) -> None:
        self._max_edges = max_edges
        # (exe, state_before, action_sig) -> {state_after: count}
        self._counts: dict[tuple[str, str, str], dict[str, int]] = defaultdict(
            lambda: defaultdict(int)
        )

    def record(self, exe: str, before_fp: str, action_sig: str, after_fp: str) -> None:
        key = (exe.lower(), before_fp, action_sig)
        if key not in self._counts and len(self._counts) >= self._max_edges:
            self._counts.pop(next(iter(self._counts)))
        self._counts[key][after_fp] += 1

    def predict(self, exe: str, before_fp: str, action_sig: str) -> dict[str, float]:
        """Return empirical distribution P(s' | s, a)."""
        dist = self._counts.get((exe.lower(), before_fp, action_sig))
        if not dist:
            return {}
        total = sum(dist.values())
        return {s: c / total for s, c in dist.items()}

    def transition_entropy(self, exe: str, before_fp: str, action_sig: str) -> float:
        """High entropy indicates state aliasing (the fingerprint is too coarse)."""
        probs = self.predict(exe, before_fp, action_sig).values()
        return -sum(p * math.log(max(p, 1e-12)) for p in probs)

    def shortest_path(self, exe: str, start_fp: str, goal_fp: str) -> list[tuple[str, str]] | None:
        """Most-probable path [(action_sig, next_fp), ...] from start_fp to goal_fp."""
        if start_fp == goal_fp:
            return []
        exe_l = exe.lower()
        adj: dict[str, list[tuple[str, str, float]]] = defaultdict(list)
        for (e, s, a), dests in self._counts.items():
            if e != exe_l:
                continue
            total = sum(dests.values())
            for nxt, cnt in dests.items():
                if nxt != s:
                    cost = -math.log(max(cnt / total, 1e-6))
                    adj[s].append((a, nxt, cost))

        pq: list[tuple[float, str, list[tuple[str, str]]]] = [(0.0, start_fp, [])]
        best: dict[str, float] = {start_fp: 0.0}
        while pq:
            cost, cur, path = heapq.heappop(pq)
            if cur == goal_fp:
                return path
            if cost > best.get(cur, float("inf")):
                continue
            for act, nxt, step_cost in adj.get(cur, ()):
                nc = cost + step_cost
                if nc < best.get(nxt, float("inf")):
                    best[nxt] = nc
                    heapq.heappush(pq, (nc, nxt, [*path, (act, nxt)]))
        return None
