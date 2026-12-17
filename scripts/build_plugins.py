"""Regenerate the Claude Code plugin and marketplace files from the installer templates.

    uv run python scripts/build_plugins.py
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from deskreins.install.claude_code import plugin_files

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for rel, text in plugin_files(version).items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {rel}")


if __name__ == "__main__":
    main()
