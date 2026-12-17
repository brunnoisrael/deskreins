"""Regenerate the Claude Desktop extension bundle folder (mcpb/), optionally pack it.

    uv run python scripts/build_mcpb.py           # write mcpb/
    uv run python scripts/build_mcpb.py --pack    # also validate and pack dist/deskreins-<v>.mcpb
"""
from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def live_tools():
    os.environ.setdefault("APPDATA", tempfile.mkdtemp(prefix="deskreins-mcpb-"))
    os.environ["DESKREINS_NO_OVERLAY"] = "1"
    os.environ.pop("DESKREINS_TOOLS", None)
    from deskreins.actionlog import ActionLog
    from deskreins.config import Config
    from deskreins.events import EventBus
    from deskreins.safety.approval import ApprovalBroker
    from deskreins.safety.control import ControlState
    from deskreins.safety.lease import InputLease
    from deskreins.safety.policy import AppPolicy
    from deskreins.server import Deps, build_app
    from deskreins.targets import ObservationStore

    tmp = Path(tempfile.mkdtemp(prefix="deskreins-mcpb-"))
    bus, cfg = EventBus(), Config()
    policy = AppPolicy(cfg, config_path=tmp / "config.toml")
    deps = Deps(bus=bus, cfg=cfg, policy=policy, broker=ApprovalBroker(bus, policy),
                control=ControlState(bus), lease=InputLease(name="Local\\deskreins-mcpb-build"),
                store=ObservationStore(), log=ActionLog(tmp / "actions.jsonl"))
    try:
        return asyncio.run(build_app(deps).list_tools())
    finally:
        deps.lease.release()


def render_icon(svg: Path, png: Path, size: int = 512) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication([])
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(svg)).render(painter)
    painter.end()
    if not image.save(str(png)):
        raise RuntimeError(f"could not write {png}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", action="store_true", help="validate with mcpb and pack into dist/")
    args = ap.parse_args()
    from deskreins.install.mcpb import BUNDLE_DIR, bundle_files, tool_summaries

    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for rel, text in bundle_files(version, tool_summaries(live_tools())).items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {rel}")
    icon = ROOT / BUNDLE_DIR / "icon.png"
    if not icon.exists():
        render_icon(ROOT / "docs" / "brand" / "logo.svg", icon)
        print(f"wrote {icon.relative_to(ROOT)}")
    if args.pack:
        npx = shutil.which("npx") or "npx"
        bundle = str(ROOT / BUNDLE_DIR)
        subprocess.run([npx, "--yes", "@anthropic-ai/mcpb", "validate", bundle], check=True)
        out = ROOT / "dist" / f"deskreins-{version}.mcpb"
        out.parent.mkdir(exist_ok=True)
        subprocess.run([npx, "--yes", "@anthropic-ai/mcpb", "pack", bundle, str(out)], check=True)
        print(f"packed {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
