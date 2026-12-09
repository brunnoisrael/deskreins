"""Command line entry point: serve / install / uninstall."""
from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="openagi-desktop")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the MCP server over stdio")
    sub.add_parser("install", help="register the server in MCP client configs")
    sub.add_parser("uninstall", help="remove the server from MCP client configs")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "serve":
        from .server import run

        run()
        return 0
    # install / uninstall are stubs until a later task implements them.
    return 0 if args.command in ("install", "uninstall") else 2


if __name__ == "__main__":
    raise SystemExit(main())
