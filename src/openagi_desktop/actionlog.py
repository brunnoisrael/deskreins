"""Append-only JSONL action log. Never records values typed into sensitive targets."""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

_MAX = 500
_SAFE_KEYS = {"target", "button", "direction", "amount", "app", "x", "y", "start", "end", "clicks"}
_REDACTED = "<redacted>"


def _cap(v):
    if isinstance(v, str):
        return v if len(v) <= _MAX else v[:_MAX] + "…"
    if isinstance(v, dict):
        return {k: _cap(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_cap(x) for x in v]
    return v


def _redact(v):
    if isinstance(v, str):
        return _REDACTED
    if isinstance(v, dict):
        return {k: _redact(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_redact(x) for x in v]
    return v


class ActionLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def write(self, tool: str, why: str, args: dict, result: str, sensitive: bool) -> None:
        try:
            if sensitive:
                safe = {k: (v if k in _SAFE_KEYS else _redact(v)) for k, v in dict(args).items()}
                result = _REDACTED
            else:
                safe = dict(args)
            entry = {"ts": time.time(), "tool": tool, "why": _cap(why), "args": _cap(safe),
                     "result": _cap(result), "sensitive": bool(sensitive)}
            line = json.dumps(entry, ensure_ascii=False, default=str)
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except Exception as exc:  # logging must never break the action path
            log.warning("action log write failed: %s", exc)
