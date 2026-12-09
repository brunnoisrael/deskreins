"""Claude Code installer/uninstaller (experimental)."""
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

_DENY_TOOL = f"mcp__{SERVER_NAME}__*"
_AGENT_TOOLS = (
    "mcp__openagi-desktop__observe, mcp__openagi-desktop__screenshot, "
    "mcp__openagi-desktop__zoom, mcp__openagi-desktop__click, "
    "mcp__openagi-desktop__type, mcp__openagi-desktop__key, "
    "mcp__openagi-desktop__scroll, mcp__openagi-desktop__drag, "
    "mcp__openagi-desktop__focus_window, mcp__openagi-desktop__launch, "
    "mcp__openagi-desktop__narrate, mcp__openagi-desktop__wait"
)


def _paths(root: Path, scope: str) -> tuple[Path, Path, Path, Path]:
    if scope == "global":
        home = Path.home()
        base = home / ".claude"
        return (
            home / ".claude.json",
            base / "settings.json",
            base / "agents" / "desktop.md",
            base / "skills" / "desktop-control" / "SKILL.md",
        )
    if scope == "project":
        base = root / ".claude"
        return (
            root / ".mcp.json",
            base / "settings.json",
            base / "agents" / "desktop.md",
            base / "skills" / "desktop-control" / "SKILL.md",
        )
    raise ValueError(f"unknown scope: {scope!r}")


def install_claude_code(root: Path, scope: str = "project") -> list[Path]:
    print("EXPERIMENTAL: not verified for Claude Code")
    mcp_path, settings_path, agent_path, skill_path = _paths(root, scope)

    mcp_cfg = json5_load(mcp_path.read_text(encoding="utf-8")) if mcp_path.exists() else {}
    if mcp_path.exists():
        backup_once(mcp_path)
    mcp_cfg.setdefault("mcpServers", {})[SERVER_NAME] = {
        "command": str(venv_python()),
        "args": ["-m", "openagi_desktop.cli", "serve"],
    }

    settings = json5_load(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    if settings_path.exists():
        backup_once(settings_path)
    deny = settings.setdefault("permissions", {}).setdefault("deny", [])
    if _DENY_TOOL not in deny:
        deny.append(_DENY_TOOL)

    agent_md = (
        "---\n"
        "name: desktop\n"
        "description: Owns ALL desktop/screen tools on the user's Windows PC. Delegate GUI tasks here.\n"
        f"tools: {_AGENT_TOOLS}\n"
        "---\n"
        "You control the user's Windows desktop through the openagi-desktop MCP tools.\n"
        "Every action requires `why` (one sentence: what and why).\n"
        "Call `observe` first and re-observe after each action.\n"
    )

    written: list[Path] = []
    written.append(write_text(mcp_path, json.dumps(mcp_cfg, indent=2) + "\n"))
    written.append(write_text(settings_path, json.dumps(settings, indent=2) + "\n"))
    written.append(write_text(agent_path, agent_md))
    written.append(write_text(skill_path, load_template("SKILL.md")))
    return written


def uninstall_claude_code(root: Path, scope: str = "project") -> list[Path]:
    mcp_path, settings_path, agent_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    if mcp_path.exists():
        mcp_cfg = json5_load(mcp_path.read_text(encoding="utf-8"))
        if SERVER_NAME in mcp_cfg.get("mcpServers", {}):
            del mcp_cfg["mcpServers"][SERVER_NAME]
            write_text(mcp_path, json.dumps(mcp_cfg, indent=2) + "\n")
    if settings_path.exists():
        settings = json5_load(settings_path.read_text(encoding="utf-8"))
        deny = settings.get("permissions", {}).get("deny", [])
        if _DENY_TOOL in deny:
            settings["permissions"]["deny"] = [d for d in deny if d != _DENY_TOOL]
            write_text(settings_path, json.dumps(settings, indent=2) + "\n")
    remove_if_exists(agent_path, removed)
    remove_if_exists(skill_path, removed)
    return removed
