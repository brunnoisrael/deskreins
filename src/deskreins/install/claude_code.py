"""Claude Code installer/uninstaller (verified with Claude Code 2.1).

Only the `desktop` subagent may drive the screen. A `permissions.deny` rule cannot do that in
Claude Code (deny rules also apply inside subagents), so the MCP server is declared inline in the
agent file instead: Claude Code connects it for that subagent only, and the main agent never sees
the tools. The main agent gets an always-on rule file (.claude/rules/) and the skill.
"""
from __future__ import annotations

import json
from pathlib import Path

from .common import (
    SERVER_NAME,
    load_jsonc_config,
    load_template,
    prune_empty,
    remove_managed,
    save_json_config,
    server_command,
    skill_text,
    write_managed,
)

# Written by installer versions before inline servers; removed on install and uninstall.
_OLD_DENY = f"mcp__{SERVER_NAME}__*"


def _paths(root: Path, scope: str) -> dict[str, Path]:
    if scope == "global":
        home = Path.home()
        base = home / ".claude"
        old_mcp = home / ".claude.json"
    elif scope == "project":
        base = root / ".claude"
        old_mcp = root / ".mcp.json"
    else:
        raise ValueError(f"unknown scope: {scope!r}")
    return {
        "agent": base / "agents" / "desktop.md",
        "skill": base / "skills" / "desktop-control" / "SKILL.md",
        "rule": base / "rules" / "deskreins.md",
        "settings": base / "settings.json",
        "old_mcp": old_mcp,
    }


def agent_markdown() -> str:
    tpl = load_template("desktop_agent.md")
    _, front, body = tpl.split("---", 2)
    desc = next(ln.split(":", 1)[1].strip() for ln in front.splitlines()
                if ln.startswith("description:"))
    cmd = server_command()
    return (
        "---\n"
        "name: desktop\n"
        f"description: {desc}\n"
        f"tools: mcp__{SERVER_NAME}__*\n"
        "mcpServers:\n"
        f"  - {SERVER_NAME}:\n"
        "      type: stdio\n"
        f"      command: {json.dumps(cmd[0])}\n"
        f"      args: {json.dumps(cmd[1:])}\n"
        "---\n" + body.lstrip("\n")
    )


def _save_or_drop(path: Path, cfg: dict, comments: bool) -> None:
    save_json_config(path, cfg, comments)  # keeps a backup either way
    if not cfg:
        path.unlink()  # only our entry was in it


def _drop_old_setup(p: dict[str, Path]) -> None:
    """Undo what earlier installer versions wrote (.mcp.json server + a deny rule that also
    blocked the subagent)."""
    if p["old_mcp"].exists():
        cfg, comments = load_jsonc_config(p["old_mcp"])
        servers = cfg.get("mcpServers")
        if isinstance(servers, dict) and SERVER_NAME in servers:
            del servers[SERVER_NAME]
            prune_empty(cfg, "mcpServers")
            _save_or_drop(p["old_mcp"], cfg, comments)
    if p["settings"].exists():
        settings, comments = load_jsonc_config(p["settings"])
        perms = settings.get("permissions")
        deny = perms.get("deny") if isinstance(perms, dict) else None
        if isinstance(deny, list) and _OLD_DENY in deny:
            perms["deny"] = [d for d in deny if d != _OLD_DENY]
            prune_empty(perms, "deny")
            prune_empty(settings, "permissions")
            _save_or_drop(p["settings"], settings, comments)


def install_claude_code(root: Path, scope: str = "project") -> list[Path]:
    p = _paths(root, scope)
    _drop_old_setup(p)
    written = [
        write_managed(p["agent"], agent_markdown()),
        write_managed(p["skill"], skill_text("claude-code")),
        write_managed(p["rule"], load_template("always_on.md")),
    ]
    if scope == "project":
        print("note: Claude Code starts the desktop agent's server only in trusted folders; "
              "accept the trust prompt when you open this project")
    return written


def uninstall_claude_code(root: Path, scope: str = "project") -> list[Path]:
    p = _paths(root, scope)
    _drop_old_setup(p)
    removed: list[Path] = []
    for key in ("agent", "skill", "rule"):
        remove_managed(p[key], removed)
    return removed
