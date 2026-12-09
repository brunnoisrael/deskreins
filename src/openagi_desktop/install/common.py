"""Shared installer utilities: venv python lookup, JSONC parsing, backups, templates."""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

SERVER_NAME = "openagi-desktop"
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_COMMENT_RE = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/')


def venv_python() -> Path:
    """Return the resolved python executable inside the active virtualenv."""
    p = Path(sys.executable).resolve()
    if sys.prefix == sys.base_prefix:
        raise RuntimeError(f"{p} is not inside a virtual environment")
    if sys.platform == "win32" and p.name.lower() != "python.exe":
        raise RuntimeError(f"expected python.exe, got {p}")
    return p


def json5_load(text: str) -> dict:
    """Parse JSON with // and /* */ comments stripped (strings preserved)."""
    cleaned = _COMMENT_RE.sub(lambda m: m.group(0) if m.group(0).startswith('"') else "", text)
    if not cleaned.strip():
        return {}
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object at top level")
    return data


def load_template(name: str) -> str:
    return (_TEMPLATES_DIR / name).read_text(encoding="utf-8")


def backup_once(path: Path) -> None:
    if path.exists():
        bak = path.with_name(path.name + ".bak")
        if not bak.exists():
            shutil.copy2(path, bak)


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def remove_if_exists(path: Path, removed: list[Path]) -> None:
    if path.exists():
        path.unlink()
        removed.append(path)
