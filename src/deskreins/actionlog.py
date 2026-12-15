"""Append-only, hash-chained JSONL action log. Never records values typed into sensitive targets.

Every entry carries `prev` (the previous entry's hash) and `hash` = sha256(prev + the entry's
canonical JSON without `hash`). Editing, deleting or reordering a past entry breaks the chain,
which `verify()` (and `deskreins log --verify`) reports. Each server run has its own `session`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_MAX = 500
_SAFE_KEYS = {"target", "button", "direction", "amount", "app", "x", "y", "start", "end", "clicks"}
_REDACTED = "<redacted>"
_EFFECT_RE = re.compile(r"^after: (changed|no_change|unverified)", re.MULTILINE)
_TAIL_BYTES = 64 * 1024
_CODE_RE = re.compile(r"([a-z_]{2,24}):")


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


def _digest(prev: str, entry: dict) -> str:
    body = json.dumps({k: v for k, v in entry.items() if k != "hash"}, ensure_ascii=False,
                      sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def effect_of(result: str) -> str:
    """The outcome class of a tool result: ok-with-effect, a refusal code, or an error."""
    if not result.startswith("ok"):
        m = _CODE_RE.match(result)  # only a bare result code, never free text (may be secret)
        return m.group(1) if m else "error"
    m = _EFFECT_RE.search(result)
    return m.group(1) if m else "ok"


def _last_hash(path: Path) -> str:
    """Hash of the last chained entry in an existing log ("" for none)."""
    try:
        with path.open("rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - _TAIL_BYTES))
            lines = f.read().decode("utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        try:
            h = json.loads(line).get("hash")
        except (json.JSONDecodeError, AttributeError):
            continue
        if isinstance(h, str):
            return h
    return ""


class ActionLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.session = uuid.uuid4().hex[:12]
        self._prev: str | None = None  # read lazily from the file on the first write

    def write(self, tool: str, why: str, args: dict, result: str, sensitive: bool) -> None:
        try:
            effect = effect_of(result)
            if sensitive:
                safe = {k: (v if k in _SAFE_KEYS else _redact(v)) for k, v in dict(args).items()}
                result = _REDACTED
            else:
                safe = dict(args)
            with self._lock:
                if self._prev is None:
                    self._prev = _last_hash(self.path)
                entry = {"ts": time.time(), "session": self.session, "tool": tool,
                         "why": _cap(why), "args": _cap(safe), "result": _cap(result),
                         "effect": effect, "sensitive": bool(sensitive), "prev": self._prev}
                entry = json.loads(json.dumps(entry, ensure_ascii=False, default=str))
                entry["hash"] = _digest(self._prev, entry)
                line = json.dumps(entry, ensure_ascii=False, default=str)
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
                self._prev = entry["hash"]
        except Exception as exc:  # logging must never break the action path
            log.warning("action log write failed: %s", exc)


@dataclass
class Verification:
    entries: int  # chained entries checked
    legacy: int  # older entries without a hash (written before the chain existed)
    broken_at: int | None  # 1-based line number of the first entry that does not verify
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.broken_at is None


def verify(path: Path) -> Verification:
    """Re-compute the chain. Any edited, removed or reordered entry is reported."""
    prev: str | None = None
    entries = legacy = 0
    with Path(path).open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                return Verification(entries, legacy, n, "not valid JSON")
            if "hash" not in e:
                if prev is not None:
                    return Verification(entries, legacy, n, "entry without a hash inside the chain")
                legacy += 1
                continue
            if prev is not None and e.get("prev") != prev:
                return Verification(entries, legacy, n, "does not follow the previous entry")
            if _digest(e.get("prev", ""), e) != e["hash"]:
                return Verification(entries, legacy, n, "content does not match its hash")
            prev = e["hash"]
            entries += 1
    return Verification(entries, legacy, None)


def session_report(path: Path, session: str | None = None) -> str:
    """Export a human- and judge-readable behavioral narrative from the action log."""
    p = Path(path)
    if not p.exists():
        return "session_report: no log file"
    rows: list[dict] = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if not rows:
        return "session_report: empty log"
    target_session = session or rows[-1].get("session", "")
    mine = [r for r in rows if r.get("session", "") == target_session] if target_session else rows
    if not mine:
        return f"session_report: no entries for session {target_session!r}"
    counts: dict[str, int] = {}
    for r in mine:
        eff = r.get("effect", "unknown")
        counts[eff] = counts.get(eff, 0) + 1
    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    lines = [f"session={target_session} steps={len(mine)} ({summary})"]
    for idx, r in enumerate(mine, 1):
        lines.append(f"{idx}. [{r.get('effect', '?')}] {r.get('tool', '?')}: {r.get('why', '')}")
    return "\n".join(lines)
