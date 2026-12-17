"""Hierarchical Beta-Bernoulli Thompson sampling over execution strategies (B2).

Learns per (exe, role, verb) which execution route ('uia', 'postmessage', 'foreground')
reliably succeeds on the user's machine, backed by a lightweight SQLite store.
"""
from __future__ import annotations

import random
import sqlite3
import threading
from pathlib import Path


class ExecutionBandit:
    """Contextual Beta-Bernoulli bandit with hierarchical pooling over (exe, role, verb)."""

    def __init__(self, db_path: Path | str = ":memory:", *, seed: int | None = None) -> None:
        self._rng = random.Random(seed)
        self._lock = threading.Lock()
        path_str = str(db_path)
        if path_str != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path_str, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS arm_stats (
                exe TEXT NOT NULL,
                role TEXT NOT NULL,
                verb TEXT NOT NULL,
                arm TEXT NOT NULL,
                alpha REAL NOT NULL DEFAULT 1.0,
                beta REAL NOT NULL DEFAULT 1.0,
                PRIMARY KEY (exe, role, verb, arm)
            )
            """
        )
        self._conn.commit()

    def _get_params(self, exe: str, role: str, verb: str, arm: str) -> tuple[float, float]:
        """Return pooled (alpha, beta) combining exact context and global fallback."""
        with self._lock:
            row = self._conn.execute(
                "SELECT alpha, beta FROM arm_stats WHERE exe=? AND role=? AND verb=? AND arm=?",
                (exe.lower(), role, verb, arm),
            ).fetchone()
            pool = self._conn.execute(
                "SELECT SUM(alpha - 1.0), SUM(beta - 1.0) FROM arm_stats WHERE role=? AND verb=? AND arm=?",
                (role, verb, arm),
            ).fetchone()
        a_exact, b_exact = row if row else (1.0, 1.0)
        p_succ = (pool[0] or 0.0) if pool else 0.0
        p_fail = (pool[1] or 0.0) if pool else 0.0
        # Weak hierarchical prior (weight 0.25) so new apps benefit from same ControlType history
        return (a_exact + 0.25 * p_succ, b_exact + 0.25 * p_fail)

    def select(self, exe: str, role: str, verb: str, arms: list[str]) -> str:
        """Sample from each arm's Beta posterior and return the highest-scoring arm."""
        if not arms:
            raise ValueError("arms must be non-empty")
        if len(arms) == 1:
            return arms[0]
        params = [(arm, *self._get_params(exe, role, verb, arm)) for arm in arms]
        with self._lock:
            best_arm = arms[0]
            best_val = -1.0
            for arm, a, b in params:
                val = self._rng.betavariate(max(1e-3, a), max(1e-3, b))
                if val > best_val:
                    best_val = val
                    best_arm = arm
            return best_arm

    def stats(self, exe: str, role: str, verb: str, arm: str) -> tuple[float, int]:
        """(posterior mean success rate, outcomes seen for this exact context)."""
        a, b = self._get_params(exe, role, verb, arm)
        with self._lock:
            row = self._conn.execute(
                "SELECT alpha, beta FROM arm_stats WHERE exe=? AND role=? AND verb=? AND arm=?",
                (exe.lower(), role, verb, arm),
            ).fetchone()
        seen = int(round(row[0] + row[1] - 2.0)) if row else 0
        return a / (a + b), seen

    def update(self, exe: str, role: str, verb: str, arm: str, success: bool) -> None:
        """Record a Bernoulli outcome (1 for verified success, 0 for no_change/failure)."""
        da = 1.0 if success else 0.0
        db = 0.0 if success else 1.0
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO arm_stats (exe, role, verb, arm, alpha, beta)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(exe, role, verb, arm) DO UPDATE SET
                    alpha = alpha + excluded.alpha - 1.0,
                    beta = beta + excluded.beta - 1.0
                """,
                (exe.lower(), role, verb, arm, 1.0 + da, 1.0 + db),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
