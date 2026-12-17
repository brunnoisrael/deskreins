"""Entry point of the deskreins Claude Desktop extension."""
import os
import sys

from deskreins.cli import main


def _on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


args = []
if _on("DESKREINS_TEXT_ONLY"):
    args += ["--vision", "off"]
if _on("DESKREINS_CORE_TOOLS"):
    args += ["--tools", "core"]
sys.exit(main(args))
