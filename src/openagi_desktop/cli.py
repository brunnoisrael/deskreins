"""Command line entry point: serve / install / uninstall."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="openagi-desktop")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the MCP server over stdio")

    inst = sub.add_parser("install", help="register the server in MCP client configs")
    inst.add_argument("--client", choices=("opencode", "claude-code", "codex"), default="opencode")
    inst.add_argument("--scope", choices=("project", "global"), default="project")
    inst.add_argument("--dir", type=Path, default=Path.cwd(), help="project root for --scope project")

    uninst = sub.add_parser("uninstall", help="remove the server from MCP client configs")
    uninst.add_argument("--client", choices=("opencode", "claude-code", "codex"), default="opencode")
    uninst.add_argument("--scope", choices=("project", "global"), default="project")
    uninst.add_argument("--dir", type=Path, default=Path.cwd(), help="project root for --scope project")
    uninst.add_argument("--purge", action="store_true", help="also delete openagi-desktop config dir")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        from .server import run

        run()
        return 0

    if args.command == "install":
        from .install import InstallError, install_claude_code, install_codex, install_opencode

        fn = {"opencode": install_opencode, "claude-code": install_claude_code, "codex": install_codex}[args.client]
        try:
            written = fn(args.dir.resolve(), args.scope)
        except InstallError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for p in written:
            print(f"wrote {p}")
        return 0

    if args.command == "uninstall":
        from .config import config_dir
        from .install import InstallError, uninstall_claude_code, uninstall_codex, uninstall_opencode

        fn = {"opencode": uninstall_opencode, "claude-code": uninstall_claude_code, "codex": uninstall_codex}[args.client]
        try:
            removed = fn(args.dir.resolve(), args.scope)
        except InstallError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        for p in removed:
            print(f"removed {p}")
        if args.purge:
            cdir = config_dir()
            if cdir.exists():
                shutil.rmtree(cdir)
                print(f"purged {cdir}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
