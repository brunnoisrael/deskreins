"""OpenCode installer/uninstaller (verified)."""
from __future__ import annotations

import json
from pathlib import Path

from .common import (
    SERVER_NAME,
    backup_once,
    json5_load,
    load_template,
    remove_if_exists,
    venv_python,
    write_text,
)

_DENY_RULE = {"action": f"{SERVER_NAME}_*", "resource": "*", "effect": "deny"}


def _paths(root: Path, scope: str) -> tuple[Path, Path, Path]:
    if scope == "global":
        base = Path.home() / ".config" / "opencode"
        return (
            base / "opencode.jsonc",
            base / "agents" / "desktop.md",
            base / "skills" / "desktop-control" / "SKILL.md",
        )
    if scope == "project":
        return (
            root / "opencode.jsonc",
            root / ".opencode" / "agents" / "desktop.md",
            root / ".agents" / "skills" / "desktop-control" / "SKILL.md",
        )
    raise ValueError(f"unknown scope: {scope!r}")


def install_opencode(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, agent_path, skill_path = _paths(root, scope)
    cfg = json5_load(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    if cfg_path.exists():
        backup_once(cfg_path)

    cfg.setdefault("$schema", "https://opencode.ai/config.json")
    mcp = cfg.setdefault("mcp", {})
    servers = mcp.setdefault("servers", {})
    servers[SERVER_NAME] = {
        "type": "local",
        "command": [str(venv_python()), "-m", "openagi_desktop.cli", "serve"],
    }
    perms = cfg.setdefault("permissions", [])
    if _DENY_RULE not in perms:
        perms.append(dict(_DENY_RULE))

    written: list[Path] = []
    written.append(write_text(cfg_path, json.dumps(cfg, indent=2) + "\n"))
    written.append(write_text(agent_path, load_template("desktop_agent.md")))
    written.append(write_text(skill_path, load_template("SKILL.md")))
    return written


def uninstall_opencode(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, agent_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    if cfg_path.exists():
        cfg = json5_load(cfg_path.read_text(encoding="utf-8"))
        servers = cfg.get("mcp", {}).get("servers", {})
        changed = False
        if SERVER_NAME in servers:
            del servers[SERVER_NAME]
            changed = True
        perms = cfg.get("permissions", [])
        if _DENY_RULE in perms:
            cfg["permissions"] = [p for p in perms if p != _DENY_RULE]
            changed = True
        if changed:
            write_text(cfg_path, json.dumps(cfg, indent=2) + "\n")
    remove_if_exists(agent_path, removed)
    remove_if_exists(skill_path, removed)
    return removed
