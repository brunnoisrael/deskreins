"""Claude Code installer/uninstaller (experimental)."""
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

    mcp_cfg, mcp_comments = load_jsonc_config(mcp_path)
    settings, settings_comments = load_jsonc_config(settings_path)
    expect(mcp_cfg, "mcpServers", dict, mcp_path)[SERVER_NAME] = {
        "command": str(venv_python()),
        "args": ["-m", "openagi_desktop.cli", "serve"],
    }

    deny = expect(expect(settings, "permissions", dict, settings_path), "deny", list, settings_path)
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
    written.append(save_json_config(mcp_path, mcp_cfg, mcp_comments))
    written.append(save_json_config(settings_path, settings, settings_comments))
    written.append(write_managed(agent_path, agent_md))
    written.append(write_managed(skill_path, load_template("SKILL.md")))
    return written


def uninstall_claude_code(root: Path, scope: str = "project") -> list[Path]:
    mcp_path, settings_path, agent_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    if mcp_path.exists():
        mcp_cfg, comments = load_jsonc_config(mcp_path)
        servers = mcp_cfg.get("mcpServers")
        if isinstance(servers, dict) and SERVER_NAME in servers:
            del servers[SERVER_NAME]
            prune_empty(mcp_cfg, "mcpServers")
            save_json_config(mcp_path, mcp_cfg, comments)
    if settings_path.exists():
        settings, comments = load_jsonc_config(settings_path)
        perms = settings.get("permissions")
        deny = perms.get("deny") if isinstance(perms, dict) else None
        if isinstance(deny, list) and _DENY_TOOL in deny:
            perms["deny"] = [d for d in deny if d != _DENY_TOOL]
            prune_empty(perms, "deny")
            prune_empty(settings, "permissions")
            save_json_config(settings_path, settings, comments)
    remove_managed(agent_path, removed)
    remove_managed(skill_path, removed)
    return removed
