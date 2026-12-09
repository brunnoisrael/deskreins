"""Append-only JSONL action log. Never records text typed into sensitive targets."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path


class ActionLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, tool: str, why: str, args: dict, result: str, sensitive: bool) -> None:
        safe = dict(args)
        if sensitive and "text" in safe:
            safe["text"] = "<redacted>"
        entry = {"ts": time.time(), "tool": tool, "why": why, "args": safe,
                 "result": result, "sensitive": bool(sensitive)}
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
