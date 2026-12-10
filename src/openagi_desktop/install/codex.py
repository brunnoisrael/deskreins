"""Codex CLI installer/uninstaller (experimental)."""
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
    venv_python,
    write_managed,
    write_text,
)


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
    data = _load(cfg_path)
    expect(data, "mcp_servers", dict, cfg_path)[SERVER_NAME] = {
        "command": str(venv_python()),
        "args": ["-m", "openagi_desktop.cli", "serve"],
    }
    written: list[Path] = []
    written.append(_save(cfg_path, data))
    written.append(write_managed(skill_path, load_template("SKILL.md")))
    return written


def uninstall_codex(root: Path, scope: str = "project") -> list[Path]:
    cfg_path, skill_path = _paths(root, scope)
    removed: list[Path] = []
    data = _load(cfg_path)
    servers = data.get("mcp_servers")
    if isinstance(servers, dict) and SERVER_NAME in servers:
        del servers[SERVER_NAME]
        prune_empty(data, "mcp_servers")
        _save(cfg_path, data)
    remove_managed(skill_path, removed)
    return removed
