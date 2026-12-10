"""OpenCode installer/uninstaller (verified)."""
from __future__ import annotations

from pathlib import Path

from .common import (
    SERVER_NAME,
    expect,
    load_jsonc_config,
    load_template,
    prune_empty,
    remove_managed,
    save_json_config,
    venv_python,
    write_managed,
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
    cfg, had_comments = load_jsonc_config(cfg_path)

    cfg.setdefault("$schema", "https://opencode.ai/config.json")
    servers = expect(expect(cfg, "mcp", dict, cfg_path), "servers", dict, cfg_path)
    servers[SERVER_NAME] = {
        "type": "local",
        "command": [str(venv_python()), "-m", "openagi_desktop.cli", "serve"],
    }
    perms = expect(cfg, "permissions", list, cfg_path)
    if _DENY_RULE not in perms:
        perms.append(dict(_DENY_RULE))

    written: list[Path] = []
    written.append(save_json_config(cfg_path, cfg, had_comments))
    written.append(write_managed(agent_path, load_template("desktop_agent.md")))
    written.append(write_managed(skill_path, load_template("SKILL.md")))
    return written


def uninstall_opencode(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, agent_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    if cfg_path.exists():
        cfg, had_comments = load_jsonc_config(cfg_path)
        changed = False
        mcp = cfg.get("mcp")
        servers = mcp.get("servers") if isinstance(mcp, dict) else None
        if isinstance(servers, dict) and SERVER_NAME in servers:
            del servers[SERVER_NAME]
            prune_empty(mcp, "servers")
            prune_empty(cfg, "mcp")
            changed = True
        perms = cfg.get("permissions")
        if isinstance(perms, list) and _DENY_RULE in perms:
            cfg["permissions"] = [p for p in perms if p != _DENY_RULE]
            prune_empty(cfg, "permissions")
            changed = True
        if changed:
            save_json_config(cfg_path, cfg, had_comments)
    remove_managed(agent_path, removed)
    remove_managed(skill_path, removed)
    return removed
