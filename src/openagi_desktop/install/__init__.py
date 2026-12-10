"""Per-client installers for openagi-desktop."""
from .claude_code import install_claude_code, uninstall_claude_code
from .codex import install_codex, uninstall_codex
from .common import InstallError, json5_load, venv_python
from .opencode import install_opencode, uninstall_opencode

__all__ = [
    "InstallError",
    "install_claude_code",
    "install_codex",
    "install_opencode",
    "json5_load",
    "uninstall_claude_code",
    "uninstall_codex",
    "uninstall_opencode",
    "venv_python",
]
