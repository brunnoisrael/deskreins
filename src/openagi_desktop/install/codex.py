"""Codex CLI installer/uninstaller (experimental)."""
from __future__ import annotations

import tomllib
from pathlib import Path

import tomli_w

from .common import (
    SERVER_NAME,
    backup_once,
    load_template,
    remove_if_exists,
    venv_python,
    write_text,
)


def _paths(root: Path, scope: str) -> tuple[Path, Path]:
    if scope == "global":
        home = Path.home()
        return (
            home / ".codex" / "config.toml",
            home / ".agents" / "skills" / "desktop-control" / "SKILL.md",
        )
    if scope == "project":
        return (
            root / ".codex" / "config.toml",
            root / ".agents" / "skills" / "desktop-control" / "SKILL.md",
        )
    raise ValueError(f"unknown scope: {scope!r}")


def install_codex(root: Path, scope: str = "project") -> list[Path]:
    print("EXPERIMENTAL: not verified for Codex")
    cfg_path, skill_path = _paths(root, scope)
    data = tomllib.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    if cfg_path.exists():
        backup_once(cfg_path)
    data.setdefault("mcp_servers", {})[SERVER_NAME] = {
        "command": str(venv_python()),
        "args": ["-m", "openagi_desktop.cli", "serve"],
    }
    written: list[Path] = []
    written.append(write_text(cfg_path, tomli_w.dumps(data)))
    written.append(write_text(skill_path, load_template("SKILL.md")))
    return written


def uninstall_codex(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    if cfg_path.exists():
        data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        if SERVER_NAME in data.get("mcp_servers", {}):
            del data["mcp_servers"][SERVER_NAME]
            write_text(cfg_path, tomli_w.dumps(data))
    remove_if_exists(skill_path, removed)
    return removed
