"""Per-harness installers for deskreins (opencode, Claude Code, Codex, Gemini CLI)."""
from .claude_code import install_claude_code, uninstall_claude_code
from .codex import install_codex, uninstall_codex
from .common import InstallError, json5_load, server_command
from .gemini import install_gemini, uninstall_gemini
from .opencode import install_opencode, uninstall_opencode

INSTALLERS = {
    "opencode": (install_opencode, uninstall_opencode),
    "claude-code": (install_claude_code, uninstall_claude_code),
    "codex": (install_codex, uninstall_codex),
    "gemini": (install_gemini, uninstall_gemini),
}

__all__ = [
    "INSTALLERS",
    "InstallError",
    "install_claude_code",
    "install_codex",
    "install_gemini",
    "install_opencode",
    "json5_load",
    "server_command",
    "uninstall_claude_code",
    "uninstall_codex",
    "uninstall_gemini",
    "uninstall_opencode",
]
