"""Left clicks on buttons and checkboxes go through UI Automation (Invoke/Toggle) in a real
window, and the app really receives them. Opens a small Qt window for a few seconds."""
import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "uia_click_target.py"


async def _drive(tmp_path, steps=(("click", "Count me"), ("click", "Count me"),
                                    ("click", "Remember me"))):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = dict(os.environ, DESKREINS_NO_OVERLAY="1", APPDATA=str(tmp_path),
               DESKREINS_VISION="off", PYTHONIOENCODING="utf-8")
    params = StdioServerParameters(command=sys.executable, args=["-m", "deskreins"], env=env)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def t(name, args):
                res = await s.call_tool(name, args)
                return "\n".join(c.text for c in res.content if c.type == "text")

            await t("wait_for", {"window": "deskreins uia click target", "why": "test window",
                                 "timeout": 15})
            await t("focus_window", {"window": "deskreins uia click target", "why": "front"})
            obs = await t("observe", {})
            ids = {m.group(2): int(m.group(1))
                   for m in re.finditer(r'\[(\d+)\] \w+ "([^"]+)"', obs)}
            out = []
            for tool, name, *extra in steps:
                args = {"target": ids[name], "why": f"{tool} {name}"}
                if extra:
                    args["text"] = extra[0]
                out.append(await t(tool, args))
                await t("observe", {})
            return out


@pytest.mark.gui
def test_uia_click_reaches_the_app(tmp_path):
    proc = subprocess.Popen([sys.executable, str(FIXTURE)], stdout=subprocess.PIPE, text=True,
                            encoding="utf-8")
    try:
        results = asyncio.run(asyncio.wait_for(_drive(tmp_path), 90))
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=10)
    assert all(r.startswith("ok:") for r in results), results
    assert "uia:invoke" in results[0] and "uia:invoke" in results[1], results
    assert "uia:toggle" in results[2], results
    last = out.strip().splitlines()[-1]
    assert last == "clicks=2 checked=True text=", out


@pytest.mark.gui
def test_uia_type_fills_an_empty_field_and_the_keyboard_appends(tmp_path):
    proc = subprocess.Popen([sys.executable, str(FIXTURE)], stdout=subprocess.PIPE, text=True,
                            encoding="utf-8")
    steps = (("type", "Search", "olá mundo"), ("type", "Search", " again"))
    try:
        results = asyncio.run(asyncio.wait_for(_drive(tmp_path, steps), 90))
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=10)
    assert all(r.startswith("ok:") for r in results), results
    assert "uia:value" in results[0], results  # empty field: set through UI Automation
    assert "uia:value" not in results[1], results  # it has text now: typing inserts at the caret
    last = out.strip().splitlines()[-1]
    assert last == "clicks=0 checked=False text=olá mundo again", out
