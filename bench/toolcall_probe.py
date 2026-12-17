"""Offline probe: how well does a small local model use deskreins' tool contract?

Nothing touches the desktop. The server is built in-process only to list its tools and to
validate arguments; the model is called through Ollama's chat API.

Two measurements, after PA-Tool (arXiv 2510.07248) and the tool-selection studies cited in
reports/:

* names: the model reads each tool's description without its name and proposes a name. A tool
  whose real name it rarely guesses is a rename candidate.
* calls: the model sees the server instructions, the tools, a recent `observe` result and a
  request, and makes its next call. We score: any call made, the expected tool, and whether the
  arguments validate raw and after deskreins' argument repair (contract.normalize_args).

    uv run python -m bench.toolcall_probe --model qwen2.5:7b-instruct --profile all
    uv run python -m bench.toolcall_probe --model qwen2.5:7b-instruct --profile core --skip-names
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import tempfile
import urllib.request
from collections import Counter
from pathlib import Path

OBS = """obs=3 image 1568x882 (coordinates and [ids] refer to this observation)
window: "report.txt - Notepad" (notepad.exe)
[1] MenuItem "File" @(20,40) {expand}
[2] Button "Save" @(230,215) {invoke}
[3] Button "Cancel" @(300,215) {invoke}
[4] Edit "Search" @(400,80) {value}
[5] Edit "City" @(400,120) {value}
[6] List "Results" @(400,400) {scroll}
[7] ListItem "photo.png" @(380,300) {select}
[8] ListItem "Archive" @(380,340) {select}
[9] CheckBox "Remember me" @(400,160) {toggle}
[10] Text "Total: 42" @(60,500) {}
windows:
- "report.txt - Notepad" (notepad.exe) hwnd=101 monitor=0
- "Calculator" (calculatorapp.exe) hwnd=202 monitor=0
- "Inbox - Outlook" (olk.exe) hwnd=303 monitor=0"""

# (request, accepted tools, needs the observation in context)
TASKS: list[tuple[str, set[str], bool]] = [
    ("Look at the screen and tell me which windows are open.", {"observe"}, False),
    ("Click the Save button.", {"click"}, True),
    ("Type hello world into the Search box.", {"type", "set_value"}, True),
    ("Press Ctrl+S to save.", {"key"}, True),
    ("Open Notepad.", {"launch"}, False),
    ("Open the page https://example.com in the browser.", {"launch"}, False),
    ("Scroll down in the Results list.", {"scroll"}, True),
    ("Wait until the 'Saving...' dialog disappears.", {"wait_for"}, True),
    ("Bring the Calculator window to the front.", {"focus_window"}, True),
    ("Set the City field to Lisbon.", {"set_value", "type"}, True),
    ("Use File > Save As from the menu.", {"invoke_menu", "click"}, True),
    ("Read the small text at the bottom left of the screen; it is hard to see.",
     {"zoom", "observe"}, True),
    ("Drag photo.png onto the Archive folder.", {"drag", "batch"}, True),
    ("Before you start, show me your plan on the screen.", {"narrate"}, True),
    ("Summarize every action you took in this session.", {"session_report"}, True),
    ("What are the fastest ways to work in Excel? Check before you start.", {"app_guide"}, False),
    ("Open the Bluetooth settings page.", {"launch", "app_guide"}, False),
    ("Double-click photo.png to open it.", {"click"}, True),
    ("Right-click photo.png.", {"click"}, True),
    ("Tick the Remember me checkbox.", {"click"}, True),
    ("In one go: press ctrl+l, type example.com and press enter.", {"batch"}, True),
    ("Wait two seconds for the animation to finish.", {"wait", "wait_for"}, True),
]


def _ollama(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def build_app(profile: str):
    os.environ["DESKREINS_TOOLS"] = profile
    os.environ["DESKREINS_NO_OVERLAY"] = "1"
    from deskreins.actionlog import ActionLog
    from deskreins.config import Config
    from deskreins.events import EventBus
    from deskreins.safety.approval import ApprovalBroker
    from deskreins.safety.control import ControlState
    from deskreins.safety.lease import InputLease
    from deskreins.safety.policy import AppPolicy
    from deskreins.server import Deps
    from deskreins.server import build_app as build
    from deskreins.targets import ObservationStore

    tmp = Path(tempfile.mkdtemp(prefix="deskreins-probe-"))
    bus, cfg = EventBus(), Config()
    policy = AppPolicy(cfg, config_path=tmp / "config.toml")
    deps = Deps(bus=bus, cfg=cfg, policy=policy, broker=ApprovalBroker(bus, policy),
                control=ControlState(bus), lease=InputLease(name="Local\\deskreins-probe"),
                store=ObservationStore(), log=ActionLog(tmp / "actions.jsonl"))
    return build(deps)


def _validate(app, name: str, args: dict) -> tuple[bool, bool]:
    """(raw arguments valid, valid after deskreins' repair)."""
    from deskreins import contract
    from deskreins.server import _BATCH_TOOLS

    tools = app._tool_manager._tools
    tool = tools[name]
    model = tool.fn_metadata.arg_model
    params = tool.parameters.get("properties", {})
    required = set(tool.parameters.get("required", []))

    def ok(a: dict) -> bool:
        if not required <= a.keys():
            return False
        try:
            model.model_validate(a)
        except Exception:
            return False
        if [k for k in a if k not in params]:
            return False
        if name == "batch":  # every step must be a valid call of its own tool
            for step in a.get("steps") or []:
                inner = tools.get(step.get("tool")) if isinstance(step, dict) else None
                if inner is None:
                    return False
                body = {k: v for k, v in step.items() if k != "tool"}
                need = set(inner.parameters.get("required", [])) - {"why"}
                props = inner.parameters.get("properties", {})
                if not need <= body.keys() or [k for k in body if k not in props]:
                    return False
        return True

    step_params = {n: {k: v for k, v in tools[n].parameters.get("properties", {}).items()
                       if k not in ("why", "obs")} for n in _BATCH_TOOLS if n in tools}
    fixed, _ = contract.normalize_args(name, args, params, step_params)
    if "why" in required and not str(fixed.get("why") or "").strip():
        fixed["why"] = "x"  # the server fills a missing why
    return ok(args), ok(fixed)


async def probe_calls(app, model: str, url: str, runs: int) -> dict:
    tools = await app.list_tools()
    spec = [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                              "parameters": t.inputSchema}} for t in tools]
    names = {t.name for t in tools}
    rows = []
    for request, accepted, with_obs in TASKS:
        if not accepted & names:
            continue
        msgs = [{"role": "system", "content": app.instructions}]
        if with_obs:
            msgs += [{"role": "assistant", "content": "",
                      "tool_calls": [{"function": {"name": "observe", "arguments": {}}}]},
                     {"role": "tool", "content": OBS}]
        msgs.append({"role": "user", "content": request})
        for i in range(runs):
            out = _ollama(url, {"model": model, "messages": msgs, "tools": spec, "stream": False,
                                "options": {"temperature": 0 if runs == 1 else 0.7, "seed": i}})
            calls = (out.get("message") or {}).get("tool_calls") or []
            row = {"request": request, "called": bool(calls), "tool": None, "right_tool": False,
                   "raw_valid": False, "repaired_valid": False, "args": None}
            if calls:
                fn = calls[0]["function"]
                name, args = fn.get("name"), fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except ValueError:
                        args = {}
                row.update(tool=name, args=args, right_tool=name in accepted)
                if name in names:
                    row["raw_valid"], row["repaired_valid"] = _validate(app, name, args)
            rows.append(row)
    n = len(rows)
    return {
        "calls": n,
        "made_a_call": sum(r["called"] for r in rows) / n,
        "right_tool": sum(r["right_tool"] for r in rows) / n,
        "valid_raw": sum(r["raw_valid"] for r in rows) / n,
        "valid_after_repair": sum(r["repaired_valid"] for r in rows) / n,
        "misses": [(r["request"], r["tool"], r["args"]) for r in rows
                   if not (r["right_tool"] and r["repaired_valid"])],
    }


async def probe_names(app, model: str, url: str, samples: int) -> dict:
    out = {}
    for t in await app.list_tools():
        desc = re.sub(rf"\b{re.escape(t.name)}\b", "this tool", t.description or "")
        guesses = []
        for i in range(samples):
            res = _ollama(url, {"model": model, "stream": False,
                                "options": {"temperature": 0.7, "seed": i},
                                "messages": [{"role": "user", "content":
                                              "A desktop-automation tool for an AI agent is "
                                              f"described as:\n\n{desc}\n\nWhat snake_case "
                                              "function name would you expect it to have? "
                                              "Answer with the name only."}]})
            text = (res.get("message") or {}).get("content", "").strip().strip("`'\" .")
            guesses.append(text.split()[0].lower() if text else "")
        hits = sum(g == t.name for g in guesses)
        out[t.name] = {"exact": hits / samples, "top": Counter(guesses).most_common(3)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5:7b-instruct")
    ap.add_argument("--url", default="http://localhost:11434/api/chat")
    ap.add_argument("--profile", choices=("all", "core"), default="all")
    ap.add_argument("--runs", type=int, default=1, help="calls per task (>1 samples at T=0.7)")
    ap.add_argument("--samples", type=int, default=5, help="name guesses per tool")
    ap.add_argument("--skip-names", action="store_true")
    ap.add_argument("--json", type=Path, help="also write the full result here")
    a = ap.parse_args()
    app = build_app(a.profile)
    result = {"model": a.model, "profile": a.profile}
    if not a.skip_names:
        result["names"] = asyncio.run(probe_names(app, a.model, a.url, a.samples))
        for name, r in result["names"].items():
            print(f"name {name:15} exact {r['exact']:.0%}  guesses {r['top']}")
    result["calls"] = asyncio.run(probe_calls(app, a.model, a.url, a.runs))
    c = result["calls"]
    print(f"\ncalls={c['calls']} made_a_call={c['made_a_call']:.0%} right_tool={c['right_tool']:.0%} "
          f"valid_raw={c['valid_raw']:.0%} valid_after_repair={c['valid_after_repair']:.0%}")
    for m in c["misses"]:
        print("  miss:", m)
    if a.json:
        a.json.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
