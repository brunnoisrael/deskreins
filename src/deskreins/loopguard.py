"""Statistical loop guard: k-repetition, period-2 alternation, and progress CUSUM (B5)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class StepRecord:
    verb: str
    target_sig: str
    outcome: str
    fp_before: str = ""
    fp_after: str = ""


class LoopGuard:
    """Detects repetitive, alternating, and zero-progress action loops."""

    def __init__(self, *, repeat_limit: int = 3, window: int = 12, max_fps: int = 500) -> None:
        self.repeat_limit = repeat_limit
        self._buf: deque[StepRecord] = deque(maxlen=window)
        self._seen_fps: deque[str] = deque(maxlen=max_fps)
        self._cusum: float = 0.0

    def record(self, rec: StepRecord) -> str | None:
        """Record a step and return a diagnostic hint if a loop is detected, else None."""
        if rec.verb in ("wait", "narrate"):
            return None
        self._buf.append(rec)

        # Update novelty CUSUM only when structural fingerprints are supplied
        if rec.fp_after:
            novel = rec.fp_after not in self._seen_fps
            if novel:
                self._seen_fps.append(rec.fp_after)
            self._cusum = max(0.0, self._cusum + (0.35 - (1.0 if novel else 0.0)))

        # 1. k-repetition of identical (verb, target, outcome)
        n = len(self._buf)
        k = 1
        for i in range(n - 2, -1, -1):
            prev = self._buf[i]
            if (prev.verb, prev.target_sig, prev.outcome) == (rec.verb, rec.target_sig, rec.outcome):
                k += 1
            else:
                break
        if k >= self.repeat_limit:
            return (
                f"\nhint: this is the same {rec.verb} with the same result {k} times in a "
                "row. Stop repeating it: observe and try another way (another element, a keyboard "
                "shortcut, scroll, wait for the app), or report partial with what you see."
            )

        # 2. Period-2 alternation: A, B, A, B
        if n >= 4:
            a1, b1, a2, b2 = self._buf[-4], self._buf[-3], self._buf[-2], self._buf[-1]
            sig_a1 = (a1.verb, a1.target_sig)
            sig_b1 = (b1.verb, b1.target_sig)
            if sig_a1 != sig_b1 and sig_a1 == (a2.verb, a2.target_sig) and sig_b1 == (b2.verb, b2.target_sig):
                return (
                    "\nhint: alternating between two actions without progress (period-2 loop). "
                    "Observe and change strategy instead of toggling back and forth."
                )

        # 3. Stalled progress CUSUM
        if self._cusum >= 2.1 and n >= 6:
            return (
                "\nhint: no new UI states reached across recent actions. "
                "Observe to verify whether the app is stuck or needs another approach."
            )

        return None
