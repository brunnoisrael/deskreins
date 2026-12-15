"""Command line entry point.

    deskreins                      run the MCP server over stdio (what MCP clients launch)
    deskreins install --client X   wire it into an agent harness (opencode, claude-code, codex, gemini)
    deskreins config               print a standard mcpServers entry for any other MCP client
    deskreins uninstall --client X
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

CLIENTS = ("opencode", "claude-code", "codex", "gemini")


def _version() -> str:
    try:
        return version("deskreins")
    except PackageNotFoundError:
        return "0+unknown"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deskreins",
        description="Windows computer-use MCP server. With no command it serves MCP over stdio.")
    parser.add_argument("--version", action="version", version=f"deskreins {_version()}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run the MCP server over stdio (the default)")

    for name, text in (("install", "set up an agent harness: server, desktop subagent, skill, "
                                    "always-on note"),
                       ("uninstall", "remove what install wrote")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--client", choices=CLIENTS, required=True)
        p.add_argument("--scope", choices=("project", "global"), default="project")
        p.add_argument("--dir", type=Path, default=Path.cwd(),
                       help="project root for --scope project (default: current folder)")
        if name == "uninstall":
            p.add_argument("--purge", action="store_true",
                           help="also delete the deskreins settings folder")

    sub.add_parser("config", help="print the mcpServers JSON entry for any MCP client "
                                  "(Cursor, VS Code, Claude Desktop, Windsurf, Gemini CLI...)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in (None, "serve"):
        from .server import run

        run()
        return 0

    from .install import INSTALLERS, InstallError, server_command

    if args.command == "config":
        cmd = server_command()
        print(json.dumps({"mcpServers": {"deskreins": {"command": cmd[0], "args": cmd[1:]}}},
                         indent=2))
        return 0

    install, uninstall = INSTALLERS[args.client]
    fn = install if args.command == "install" else uninstall
    try:
        paths = fn(args.dir.resolve(), args.scope)
    except InstallError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    verb = "wrote" if args.command == "install" else "removed"
    for p in paths:
        print(f"{verb} {p}")
    if args.command == "uninstall" and args.purge:
        from .config import config_dir

        cdir = config_dir()
        if cdir.exists():
            shutil.rmtree(cdir)
            print(f"purged {cdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
