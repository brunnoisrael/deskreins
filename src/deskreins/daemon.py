"""Thin CLI: one long-lived local server, many short `deskreins call` commands.

Element ids and the coordinate space belong to the observation that made them, so a fresh
process per command could never click `[12]` from the observe before. `deskreins daemon` keeps
one server (observations, overlay, stop hotkey, input lease) alive and serves MCP over
streamable HTTP on 127.0.0.1 with a random port and a bearer token. `deskreins call` finds it
through daemon.json in the settings folder (starting it when needed), sends one tool call and
prints the text result, so an agent with only a shell can drive the desktop:

    deskreins call observe
    deskreins call click target=12 why="open the File menu"
    deskreins daemon --stop
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .config import config_dir

STATE_FILE = "daemon.json"
DEFAULT_IDLE_MINUTES = 30.0


def state_path() -> Path:
    return config_dir() / STATE_FILE


def read_state(path: Path | None = None) -> dict | None:
    try:
        return json.loads((path or state_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TokenGate:
    """ASGI wrapper: every request needs `Authorization: Bearer <token>`; POST /shutdown stops
    the server; any request counts as activity for the idle timeout.

    Before the token, it refuses what a web page could send: a Host other than 127.0.0.1 or
    localhost on our port (DNS rebinding) and any Origin header (browsers send one on
    cross-site requests; the CLI never does)."""

    def __init__(self, inner, token: str, on_shutdown, port: int = 0):
        self.inner, self.token, self.on_shutdown = inner, token, on_shutdown
        self.hosts = ({f"127.0.0.1:{port}", f"localhost:{port}"} if port
                      else {"127.0.0.1", "localhost"})
        self.last_activity = time.monotonic()

    def _host_ok(self, host: str) -> bool:
        host = host.strip().lower()
        if self.hosts == {"127.0.0.1", "localhost"}:  # port unknown (tests): match the name
            host = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        return host in self.hosts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        if not self._host_ok(headers.get(b"host", b"").decode("latin-1")):
            return await _plain(send, 403, "host not allowed")
        if headers.get(b"origin") is not None:
            return await _plain(send, 403, "cross-origin requests are not allowed")
        got = headers.get(b"authorization", b"").decode("latin-1")
        if not hmac.compare_digest(got, f"Bearer {self.token}"):
            return await _plain(send, 401, "missing or wrong token")
        self.last_activity = time.monotonic()
        if scope.get("path") == "/shutdown" and scope.get("method") == "POST":
            self.on_shutdown()
            return await _plain(send, 200, "stopping")
        return await self.inner(scope, receive, send)


async def _plain(send, status: int, text: str) -> None:
    body = text.encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def serve(app, path: Path | None = None, port: int = 0,
          idle_minutes: float = DEFAULT_IDLE_MINUTES) -> None:
    """Serve `app` (a FastMCP) on 127.0.0.1 until /shutdown, idle timeout or Ctrl+C."""
    import uvicorn

    path = path or state_path()
    token = secrets.token_urlsafe(32)
    port = port or _free_port()
    app.settings.stateless_http = True  # each CLI call is its own client; state lives here
    app.settings.json_response = True
    server: uvicorn.Server | None = None

    def stop() -> None:
        if server is not None:
            server.should_exit = True

    gate = TokenGate(app.streamable_http_app(), token, stop, port=port)
    server = uvicorn.Server(uvicorn.Config(gate, host="127.0.0.1", port=port,
                                           log_level="warning", lifespan="on"))

    async def main() -> None:
        async def idle_watch() -> None:
            while not server.should_exit:
                await asyncio.sleep(5)
                if idle_minutes > 0 and time.monotonic() - gate.last_activity > idle_minutes * 60:
                    server.should_exit = True

        watcher = asyncio.create_task(idle_watch())
        serving = asyncio.create_task(server.serve())
        while not server.started and not serving.done():
            await asyncio.sleep(0.05)
        if server.started:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"port": port, "token": token, "pid": os.getpid()}),
                           encoding="utf-8")
            _owner_only(tmp)
            os.replace(tmp, path)
        try:
            await serving
        finally:
            watcher.cancel()
            state = read_state(path)
            if state and state.get("pid") == os.getpid():
                with contextlib.suppress(OSError):
                    path.unlink()

    asyncio.run(main())


def _owner_only(path: Path) -> None:
    """Best effort: only the current user (and SYSTEM) may read the token file."""
    if sys.platform != "win32":
        with contextlib.suppress(OSError):
            os.chmod(path, 0o600)
        return
    user = os.environ.get("USERNAME")
    if not user:
        return
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F",
                        "/grant:r", "*S-1-5-18:F"], capture_output=True, timeout=10,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# ---------------------------------------------------------------- client side

def _alive(state: dict) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(state["port"])), timeout=1):
            return True
    except (OSError, KeyError, ValueError, TypeError):
        return False


def start_detached(timeout_s: float = 30.0, path: Path | None = None) -> dict:
    """Start `deskreins daemon` in the background and wait until it is listening."""
    path = path or state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    log = open(path.parent / "daemon.log", "ab")  # noqa: SIM115 - handed to the child
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    subprocess.Popen([sys.executable, "-m", "deskreins", *_server_flags(), "daemon"],
                     stdin=subprocess.DEVNULL, stdout=log, stderr=log, close_fds=True,
                     creationflags=flags)
    log.close()
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        state = read_state(path)
        if state and _alive(state):
            return state
        time.sleep(0.2)
    raise RuntimeError(f"the daemon did not start in {timeout_s:.0f}s; see {path.parent / 'daemon.log'}")


def _server_flags() -> list[str]:
    flags = []
    for env, flag in (("DESKREINS_VISION", "--vision"), ("DESKREINS_TOOLS", "--tools")):
        if os.environ.get(env):
            flags += [flag, os.environ[env]]
    return flags


def ensure_running(start: bool = True, path: Path | None = None) -> dict | None:
    state = read_state(path)
    if state and _alive(state):
        return state
    return start_detached(path=path) if start else None


def stop(path: Path | None = None) -> bool:
    import httpx

    state = read_state(path)
    if not state or not _alive(state):
        return False
    with contextlib.suppress(httpx.HTTPError):
        httpx.post(f"http://127.0.0.1:{state['port']}/shutdown",
                   headers={"Authorization": f"Bearer {state['token']}"}, timeout=5)
    return True


def parse_args(pairs: list[str]) -> dict[str, Any]:
    """`key=value` pairs; a value that parses as JSON (12, true, {"x":1}, [..]) is taken as
    JSON, anything else as a string. A single bare JSON object is the whole argument dict."""
    if len(pairs) == 1 and pairs[0].lstrip().startswith("{"):
        return json.loads(pairs[0])
    out: dict[str, Any] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"expected key=value, got {pair!r}")
        try:
            out[key] = json.loads(value)
        except ValueError:
            out[key] = value
    return out


async def _call(state: dict, tool: str | None, args: dict) -> tuple[list, bool]:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    url = f"http://127.0.0.1:{state['port']}/mcp"
    http = httpx.AsyncClient(headers={"Authorization": f"Bearer {state['token']}"},
                             timeout=httpx.Timeout(30, read=600))  # wait_for can take minutes
    async with http, streamable_http_client(url, http_client=http) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if tool is None:
                return (await session.list_tools()).tools, False
            res = await session.call_tool(tool, args)
            return res.content, bool(res.isError)


def call(tool: str, args: dict, path: Path | None = None, image_dir: Path | None = None,
         start: bool = True) -> tuple[str, bool]:
    """Run one tool call on the daemon. Returns (printable text, is_error). Images are saved
    as PNG files and named in the text, so a shell-only agent can open them."""
    state = ensure_running(start=start, path=path)
    if state is None:
        return "error: no deskreins daemon is running; start one with: deskreins daemon", True
    content, is_error = asyncio.run(_call(state, tool, args))
    image_dir = image_dir or (config_dir() / "cli")
    lines = []
    for i, block in enumerate(content):
        kind = getattr(block, "type", "")
        if kind == "text":
            lines.append(block.text)
        elif kind == "image":
            image_dir.mkdir(parents=True, exist_ok=True)
            ext = ".png" if "png" in (block.mimeType or "") else ".jpg"
            target = image_dir / f"{tool}-{int(time.time() * 1000)}-{i}{ext}"
            target.write_bytes(base64.b64decode(block.data))
            lines.append(f"image: {target}")
    return "\n".join(lines), is_error


def list_tools(path: Path | None = None, start: bool = True) -> list:
    state = ensure_running(start=start, path=path)
    if state is None:
        return []
    return asyncio.run(_call(state, None, {}))[0]
