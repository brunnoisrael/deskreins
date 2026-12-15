"""Gemini CLI installer/uninstaller.

Gemini CLI loads MCP servers from `mcpServers` in settings.json and appends their instructions
to the system prompt; its always-on context file is GEMINI.md. The server goes into
settings.json (without `trust`, so the user still confirms tool calls) and the operating guide
into a marked block of GEMINI.md (the rest of the file is never touched).
"""
from __future__ import annotations

from pathlib import Path

from .codex import skill_markdown
from .common import (
    SERVER_NAME,
    backup,
    expect,
    load_jsonc_config,
    load_template,
    prune_empty,
    save_json_config,
    server_command,
    write_text,
)

BEGIN = f"<!-- {SERVER_NAME}:begin (managed by the {SERVER_NAME} installer) -->"
END = f"<!-- {SERVER_NAME}:end -->"
_TIMEOUT_MS = 600_000  # per tool call; wait_for and approvals can take a while


def _paths(root: Path, scope: str) -> tuple[Path, Path]:
    if scope == "global":
        home = Path.home() / ".gemini"
        return home / "settings.json", home / "GEMINI.md"
    if scope == "project":
        return root / ".gemini" / "settings.json", root / "GEMINI.md"
    raise ValueError(f"unknown scope: {scope!r}")


def context_markdown() -> str:
    """Always-on note plus the operating guide (Gemini CLI has no skill to load on demand)."""
    note = load_template("codex_agents.md").strip().replace(
        "Before using them, follow the `desktop-control` skill.",
        "Before using them, follow the guide below.")
    _, _, guide = skill_markdown().split("---", 2)
    return f"{note}\n\n### How to operate the screen\n\n{guide.strip()}\n"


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
    block = f"{BEGIN}\n{context_markdown().strip()}\n{END}\n"
    new = (base.rstrip("\n") + "\n\n" + block) if base.strip() else block
    if new != old:
        backup(path)
        write_text(path, new)
    return path


def install_gemini(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, ctx_path = _paths(root, scope)
    cfg, had_comments = load_jsonc_config(cfg_path)
    cmd = server_command()
    expect(cfg, "mcpServers", dict, cfg_path)[SERVER_NAME] = {
        "command": cmd[0],
        "args": cmd[1:],
        "timeout": _TIMEOUT_MS,
    }
    return [save_json_config(cfg_path, cfg, had_comments), _write_block(ctx_path)]


def uninstall_gemini(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, ctx_path = _paths(root, scope)
    removed: list[Path] = []
    if cfg_path.exists():
        cfg, had_comments = load_jsonc_config(cfg_path)
        servers = cfg.get("mcpServers")
        if isinstance(servers, dict) and SERVER_NAME in servers:
            del servers[SERVER_NAME]
            prune_empty(cfg, "mcpServers")
            if cfg:
                save_json_config(cfg_path, cfg, had_comments)
            else:
                backup(cfg_path)
                cfg_path.unlink()
            removed.append(cfg_path)
    if ctx_path.exists():
        old = ctx_path.read_text(encoding="utf-8")
        new = _strip_block(old)
        if new != old:
            backup(ctx_path)
            if new.strip():
                write_text(ctx_path, new)
            else:
                ctx_path.unlink()
            removed.append(ctx_path)
    return removed
