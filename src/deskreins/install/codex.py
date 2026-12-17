"""Codex CLI installer/uninstaller.

Codex subagents inherit the parent's MCP servers, so the tools cannot be reserved for a
subagent as in opencode or Claude Code: the main agent uses them itself. It gets the operating
guide as the `desktop-control` skill and a short always-on block in AGENTS.md (between markers,
so the rest of the file is never touched).
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import tomli_w

from .common import (
    SERVER_NAME,
    InstallError,
    backup,
    expect,
    load_template,
    prune_empty,
    remove_managed,
    server_command,
    write_managed,
    write_text,
)

BEGIN = f"<!-- {SERVER_NAME}:begin (managed by the {SERVER_NAME} installer) -->"
END = f"<!-- {SERVER_NAME}:end -->"
_STARTUP_TIMEOUT_S = 30  # first start imports Qt and warms up UI Automation
# Codex's default is 60 s per tool call: a batch with waits, or an overlay confirmation the user
# takes time to answer, would be cut off as an error.
_TOOL_TIMEOUT_S = 300


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise InstallError(f"{path}: not valid TOML ({e}); fix it and run install again") from None


def _save(path: Path, data: dict) -> Path:
    bak = backup(path)
    if bak is not None:
        print(f"note: comments in {path.name} are not kept when it is rewritten; "
              f"the original is saved at {bak}")
    return write_text(path, tomli_w.dumps(data))


def _paths(root: Path, scope: str) -> tuple[Path, Path, Path]:
    if scope == "global":
        home = Path.home()
        return (home / ".codex" / "config.toml",
                home / ".agents" / "skills" / "desktop-control" / "SKILL.md",
                home / ".codex" / "AGENTS.md")
    if scope == "project":
        return (root / ".codex" / "config.toml",
                root / ".agents" / "skills" / "desktop-control" / "SKILL.md",
                root / "AGENTS.md")
    raise ValueError(f"unknown scope: {scope!r}")


def skill_markdown() -> str:
    """The desktop subagent's operating guide, as a skill for the main agent."""
    _, _, body = load_template("desktop_agent.md").split("---", 2)
    head, sep, rest = body.partition("## Calling the tools")
    if sep:  # drop the opencode/subagent-specific section
        rest = rest[rest.index("\n## "):]
        body = head + rest.lstrip("\n")
    return (
        "---\n"
        "name: desktop-control\n"
        "description: Use before operating the user's Windows screen with the deskreins tools "
        "(observe, click, type, key, scroll, drag, launch...): how to work step by step, verify, "
        "finish the task and report.\n"
        "---\n" + body.strip() + "\n"
    )


def _strip_block(text: str) -> str:
    while BEGIN in text and END in text:
        a = text.index(BEGIN)
        b = text.index(END, a) + len(END)
        text = (text[:a].rstrip("\n") + "\n\n" + text[b:].lstrip("\n")).strip("\n")
        text = text + "\n" if text else ""
    return text


def _write_block(path: Path) -> Path:
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    base = _strip_block(old)
    block = f"{BEGIN}\n{load_template('codex_agents.md').strip()}\n{END}\n"
    new = (base.rstrip("\n") + "\n\n" + block) if base.strip() else block
    if new != old:
        backup(path)
        write_text(path, new)
    return path


def install_codex(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, skill_path, agents_path = _paths(root, scope)
    data = _load(cfg_path)
    cmd = server_command()
    expect(data, "mcp_servers", dict, cfg_path)[SERVER_NAME] = {
        "command": cmd[0],
        "args": cmd[1:],
        "startup_timeout_sec": _STARTUP_TIMEOUT_S,
        "tool_timeout_sec": _TOOL_TIMEOUT_S,
    }
    if scope == "project":
        print("note: Codex reads .codex/config.toml only in trusted projects; "
              "trust this folder when Codex asks")
    return [_save(cfg_path, data),
            write_managed(skill_path, skill_markdown()),
            _write_block(agents_path)]


def uninstall_codex(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, skill_path, agents_path = _paths(root, scope)
    removed: list[Path] = []
    data = _load(cfg_path)
    servers = data.get("mcp_servers")
    if isinstance(servers, dict) and SERVER_NAME in servers:
        del servers[SERVER_NAME]
        prune_empty(data, "mcp_servers")
        _save(cfg_path, data)
        removed.append(cfg_path)
    remove_managed(skill_path, removed)
    if agents_path.exists():
        old = agents_path.read_text(encoding="utf-8")
        new = _strip_block(old)
        if new != old:
            backup(agents_path)
            if new.strip():
                write_text(agents_path, new)
            else:
                agents_path.unlink()
            removed.append(agents_path)
    return removed
