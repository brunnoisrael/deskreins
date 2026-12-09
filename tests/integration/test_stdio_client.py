"""Spawn the real server over stdio; list tools and observe (read-only screenshot).

No action tools are called. Hooks and overlay are disabled via env. The screenshot stays in
this process (never sent to a model).
"""
import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / ".venv" / "Scripts" / "python.exe"


async def _session():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=str(PY if PY.exists() else Path(sys.executable)),
        args=["-m", "openagi_desktop.cli", "serve"],
        env={"OPENAGI_NO_OVERLAY": "1", "OPENAGI_NO_HOOKS": "1", "OPENAGI_NO_RELEASE_STALE": "1",
             "PYTHONPATH": str(ROOT / "src")},
        cwd=str(ROOT),
    )
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            init = await s.initialize()
            tools = (await s.list_tools()).tools
            res = await s.call_tool("observe", {})
            return init, tools, res


@pytest.mark.gui
def test_stdio_initialize_list_observe():
    init, tools, res = asyncio.run(asyncio.wait_for(_session(), 90))
    assert init.serverInfo.name == "openagi-desktop"
    names = {t.name for t in tools}
    assert {"observe", "click", "type", "key", "drag", "wait"} <= names
    assert not res.isError
    kinds = [c.type for c in res.content]
    assert kinds.count("image") == 1 and kinds.count("text") == 1
    img = next(c for c in res.content if c.type == "image")
    assert img.mimeType in ("image/png", "image/jpeg")
    text = next(c for c in res.content if c.type == "text").text
    assert text.startswith("obs=")
