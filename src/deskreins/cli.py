"""Command line entry point.

    deskreins                      run the MCP server over stdio (what MCP clients launch)
    deskreins install --client X   wire it into an agent harness (opencode, claude-code, codex, gemini)
    deskreins config               print a standard mcpServers entry for any other MCP client
    deskreins uninstall --client X
    deskreins log [--tail N] [--verify]   read or verify the local action log
    deskreins call <tool> [key=value ...]  one tool call from a shell (starts the daemon)
    deskreins tools                        list the tools and their parameters
    deskreins daemon [--stop|--status]     the local server that `call` talks to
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
    vision_help = ("on (default): results include screenshots; off: text only, for models "
                   "that cannot read images")
    parser.add_argument("--vision", choices=("on", "off"), default=None, help=vision_help)
    tools_help = ("all (default): every tool; core: 11 tools, for small models that pick the "
                  "wrong tool when there are many")
    parser.add_argument("--tools", choices=("all", "core"), default=None, help=tools_help)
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
        if name == "install":
            p.add_argument("--vision", choices=("on", "off"), default=None, dest="install_vision",
                           help=vision_help + " (written into the client config)")
            p.add_argument("--tools", choices=("all", "core"), default=None, dest="install_tools",
                           help=tools_help + " (written into the client config)")
        if name == "uninstall":
            p.add_argument("--purge", action="store_true",
                           help="also delete the deskreins settings folder")

    p = sub.add_parser("log", help="show the last actions from the local log, or verify its "
                                   "hash chain")
    p.add_argument("--tail", type=int, default=20, help="how many entries to show (default 20)")
    p.add_argument("--verify", action="store_true",
                   help="check that no entry was edited, removed or reordered")
    p.add_argument("--report", action="store_true",
                   help="print a behavioral session narrative from the action log")
    p.add_argument("--session", default=None, help="session id for --report (default latest)")

    p = sub.add_parser("call", help="run one tool from a shell, e.g. `deskreins call click "
                                    "target=12 why=\"open File\"` (starts the daemon if needed)")
    p.add_argument("tool")
    p.add_argument("args", nargs="*", help="key=value pairs (values parsed as JSON when they "
                                           "can be), or one JSON object")
    p.add_argument("--no-start", action="store_true", help="fail instead of starting the daemon")
    sub.add_parser("tools", help="list the tools with their parameters (starts the daemon)")
    p = sub.add_parser("daemon", help="run the local server that `call` uses, in the foreground; "
                                      "it keeps observations between calls")
    p.add_argument("--stop", action="store_true", help="stop the running daemon")
    p.add_argument("--status", action="store_true", help="say whether a daemon is running")
    p.add_argument("--idle-minutes", type=float, default=None,
                   help="exit after this many minutes without calls (default 30, 0 = never)")

    sub.add_parser("config", help="print the mcpServers JSON entry for any MCP client "
                                  "(Cursor, VS Code, Claude Desktop, Windsurf, Gemini CLI...)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    import os

    if args.vision:
        os.environ["DESKREINS_VISION"] = args.vision
    if args.tools:
        os.environ["DESKREINS_TOOLS"] = args.tools
    if args.command in (None, "serve"):
        from .server import run

        run()
        return 0
    if args.command in ("call", "tools", "daemon"):
        return _daemon_command(args)

    if args.command == "log":
        return _log_command(args)

    from .install import INSTALLERS, InstallError, server_command
    from .install import common as install_common

    vision = getattr(args, "install_vision", None) or args.vision
    tools = getattr(args, "install_tools", None) or args.tools
    install_common.SERVER_ARGS[:] = ((["--vision", vision] if vision else [])
                                     + (["--tools", tools] if tools else []))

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


def _log_command(args) -> int:
    import time

    from .actionlog import session_report, verify
    from .config import config_dir

    path = config_dir() / "actions.jsonl"
    if not path.exists():
        print(f"no action log yet ({path})")
        return 0
    if args.report:
        print(session_report(path, session=args.session))
        return 0
    if args.verify:
        v = verify(path)
        if v.ok:
            print(f"ok: {v.entries} chained entries verified"
                  + (f" ({v.legacy} older entries predate the chain)" if v.legacy else ""))
            return 0
        print(f"BROKEN at line {v.broken_at}: {v.reason} ({v.entries} entries verified before it)")
        return 2
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    for e in rows[-max(1, args.tail):]:
        when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("ts", 0)))
        first = str(e.get("result", "")).splitlines()[0][:70] if e.get("result") else ""
        print(f"{when}  {e.get('session', '-'):12}  {e.get('tool', '?'):12}  "
              f"{e.get('effect', '-'):13}  {str(e.get('why', ''))[:50]}  -> {first}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _daemon_command(args: argparse.Namespace) -> int:
    from . import daemon

    for stream in (sys.stdout, sys.stderr):  # window titles carry any script; agents read UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.command == "daemon":
        if args.stop:
            print("stopped" if daemon.stop() else "no daemon was running")
            return 0
        if args.status:
            state = daemon.read_state()
            alive = bool(state and daemon._alive(state))
            print(f"running pid={state['pid']} port={state['port']}" if alive else "not running")
            return 0 if alive else 1
        if daemon.ensure_running(start=False):
            print("a daemon is already running", file=sys.stderr)
            return 1
        from .server import run

        run(daemon=True, idle_minutes=args.idle_minutes)
        return 0
    try:
        if args.command == "tools":
            for t in daemon.list_tools():
                props = (t.inputSchema or {}).get("properties", {})
                need = set((t.inputSchema or {}).get("required", []))
                params = " ".join(k if k in need else f"[{k}]" for k in props)
                first = (t.description or "").strip().split("\n")[0]
                print(f"{t.name} {params}\n    {first}")
            return 0
        text, is_error = daemon.call(args.tool, daemon.parse_args(args.args),
                                     start=not args.no_start)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(text)
    return 1 if is_error else 0
