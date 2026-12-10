"""Shared installer utilities: venv python lookup, JSONC parsing, backups, templates."""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

SERVER_NAME = "openagi-desktop"
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_COMMENT_RE = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/')
# Marks files the installer generated; uninstall only deletes files that still carry it.
MANAGED_MARK = "<!-- managed by the openagi-desktop installer; reinstall overwrites this file -->"


class InstallError(Exception):
    """A user config the installer cannot safely change (clear message, no traceback)."""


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


def backup(path: Path) -> Path | None:
    """Copy `path` to a new backup before changing it: <name>.bak the first time, then
    <name>.bak-<timestamp>, so every earlier version stays recoverable."""
    if not path.exists():
        return None
    bak = path.with_name(path.name + ".bak")
    if bak.exists():
        if bak.read_bytes() == path.read_bytes():
            return bak
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bak = path.with_name(f"{path.name}.bak-{stamp}")
        n = 1
        while bak.exists():
            bak = path.with_name(f"{path.name}.bak-{stamp}-{n}")
            n += 1
    shutil.copy2(path, bak)
    return bak


def load_jsonc_config(path: Path) -> tuple[dict, bool]:
    """Read a JSON/JSONC config for editing. Returns (data, had_comments).
    Raises InstallError (never a raw traceback) when it is not a JSON object."""
    if not path.exists():
        return {}, False
    text = path.read_text(encoding="utf-8")
    try:
        data = json5_load(text)
    except (ValueError, json.JSONDecodeError) as e:
        raise InstallError(f"{path}: not valid JSON ({e}); fix it and run install again") from None
    stripped = _COMMENT_RE.sub(lambda m: m.group(0) if m.group(0).startswith('"') else "", text)
    return data, stripped != text


def save_json_config(path: Path, data: dict, had_comments: bool) -> Path:
    bak = backup(path)
    if had_comments:
        print(f"note: {path.name} had comments, which are not kept when it is rewritten; "
              f"the original is saved at {bak}")
    return write_text(path, json.dumps(data, indent=2) + "\n")


def expect(container: dict, key: str, kind: type, where: Path):
    """container.setdefault(key, kind()) but refusing a value of the wrong type."""
    val = container.setdefault(key, kind())
    if not isinstance(val, kind):
        raise InstallError(f"{where}: \"{key}\" must be a {'list' if kind is list else 'object'}; "
                           "fix it and run install again")
    return val


def write_managed(path: Path, text: str) -> Path:
    """Write a generated file. A file there that we did not generate is backed up first."""
    if path.exists() and MANAGED_MARK not in path.read_text(encoding="utf-8", errors="replace"):
        bak = backup(path)
        print(f"note: {path} was not written by the installer; saved it at {bak}")
    body = text if text.endswith("\n") else text + "\n"
    return write_text(path, body + "\n" + MANAGED_MARK + "\n")


def remove_managed(path: Path, removed: list[Path]) -> None:
    """Delete a generated file, but never one the user wrote or rewrote."""
    if not path.exists():
        return
    if MANAGED_MARK not in path.read_text(encoding="utf-8", errors="replace"):
        print(f"kept {path} (not written by the installer, or edited since)")
        return
    path.unlink()
    removed.append(path)


def prune_empty(container: dict, *keys: str) -> None:
    for k in keys:
        if k in container and container[k] in ({}, []):
            del container[k]


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def remove_if_exists(path: Path, removed: list[Path]) -> None:
    if path.exists():
        path.unlink()
        removed.append(path)
