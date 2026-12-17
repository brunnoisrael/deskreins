# ruff: noqa: F811
"""The tool contract a weak agent sees: flat schemas, tolerant arguments, teaching errors,
and a text-only (vision off) mode."""
from __future__ import annotations

import json

import pytest
from tests.test_server import app, call, deps  # noqa: F401

from deskreins import contract
from deskreins.uia import Element

pytestmark = pytest.mark.anyio


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


async def test_schemas_are_flat_documented_and_portable(app):
    tools = await app.list_tools()
    assert [t.name for t in tools] == [t.name for t in await app.list_tools()]  # stable order
    for t in tools:
        schema = t.inputSchema
        nodes = list(_walk(schema))
        assert not any("title" in n for n in nodes), t.name
        assert not any({"type": "null"} in n.get("anyOf", []) for n in nodes), t.name
        assert not any(n.get("default", 0) is None for n in nodes), t.name
        assert "$ref" not in json.dumps(schema) and "$defs" not in schema
        assert schema["type"] == "object" and "anyOf" not in schema
        for name, prop in schema["properties"].items():
            assert prop.get("description"), f"{t.name}.{name} has no description"
    by = {t.name: t.inputSchema for t in tools}
    assert by["click"]["properties"]["button"]["enum"] == ["left", "right", "middle"]
    assert by["scroll"]["properties"]["direction"]["enum"] == ["up", "down", "left", "right"]
    assert by["click"]["properties"]["obs"] == {"type": "integer",
                                                 "description": contract.OBS_DOC}
    assert by["batch"]["properties"]["steps"]["maxItems"] == 20


async def test_synonyms_points_and_json_strings_are_accepted_with_a_note(app, deps):
    await call(app, "observe", {})
    r = await call(app, "click", {"element": 2, "reason": "save"})
    assert r.startswith("ok:") and "read `reason` as `why`" in r and "read `element` as `target`" in r
    r = await call(app, "click", {"x": 10, "y": 20, "why": "x"})
    assert r.startswith("ok:") and 'read x/y as target' in r
    r = await call(app, "scroll", {"direction": "down", "count": 3, "why": "x"})
    assert r.startswith("ok:") and "read `count` as `amount`" in r
    r = await call(app, "batch", {"steps": '[{"action": "key", "key": "enter"}]', "why": "x"})
    assert "batch done, 1/1" in r
    assert "parsed `steps` from a JSON string" in r and "step 1: read `key` as `keys`" in r


async def test_missing_why_is_filled_and_unknown_arguments_are_named(app, deps):
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "double": True})
    assert r.startswith("ok:"), r
    assert "`why` was missing" in r
    assert "ignored unknown argument(s) double; click takes target, why" in r
    assert deps.log.path.read_text(encoding="utf-8").count("click target=2") == 1


async def test_validation_errors_teach_the_right_call(app, deps):
    res = await app.call_tool("click", {"why": "x", "count": "abc"})
    assert res.isError
    text = res.content[0].text
    assert text.startswith("bad_args: click: missing `target`")
    assert "`count` got \"abc\"" in text
    assert "usage: click(target: integer|object|string, why: string, button?: left|right|middle" in text
    assert "example: click(target=12" in text


async def test_unknown_id_names_the_valid_ids(app, deps):
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 99, "why": "x"})
    assert "element id 99 is not in the latest observation obs=1 (ids 1..2)" in r


def test_normalize_does_not_steal_real_parameters():
    params = {"target": {}, "text": {}, "why": {}, "obs": {}}
    args, notes = contract.normalize_args("type", {"value": "hi", "name": "Save", "why": "w"},
                                          params)
    assert args == {"text": "hi", "target": "Save", "why": "w"} and len(notes) == 2
    args, notes = contract.normalize_args("set_value", {"target": 3, "text": "a", "why": "w"},
                                          {"target": {}, "text": {}, "why": {}})
    assert notes == []
    region = {"type": "object"}
    args, notes = contract.normalize_args("zoom", {"region": [0, 0, 10, 10]}, {"region": region})
    assert args["region"] == {"x1": 0, "y1": 0, "x2": 10, "y2": 10}


async def test_vision_off_sends_text_only(app, deps, monkeypatch):
    res = await app.call_tool("observe", {"image": False})
    assert [c.type for c in res] == ["text"] and "vision off" in res[0].text
    monkeypatch.setenv("DESKREINS_VISION", "off")
    for name, args in (("observe", {}), ("screenshot", {})):
        res = await app.call_tool(name, args)
        assert [c.type for c in res] == ["text"], name
    deps.ocr = lambda img, m, win, start, max_words=80: [
        Element(start, "Total: 42", "OcrText", (100, 100, 180, 120), frozenset(), False, True, 5),
        Element(start + 1, "Far away", "OcrText", (700, 500, 780, 520), frozenset(), False, True, 5)]
    await call(app, "observe", {})
    r = await call(app, "zoom", {"region": {"x1": 50, "y1": 50, "x2": 300, "y2": 300}})
    assert '"Total: 42" @(' in r and "Far away" not in r
    monkeypatch.setenv("DESKREINS_VISION", "on")
    res = await app.call_tool("observe", {})
    assert sorted(c.type for c in res) == ["image", "text"]


def test_install_vision_off_is_written_into_the_server_command(tmp_path, monkeypatch):
    from deskreins import cli
    from deskreins.install import common

    monkeypatch.setattr(common, "SERVER_ARGS", [])
    assert cli.main(["install", "--client", "codex", "--dir", str(tmp_path),
                     "--vision", "off"]) == 0
    text = (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert '"--vision"' in text and '"off"' in text


async def test_note_after_several_unverified_actions(app, deps):
    await call(app, "observe", {})
    texts = [await call(app, "key", {"keys": f"f{i}", "why": "x"}) for i in range(1, 6)]
    assert ["actions since you last observed" in t for t in texts] == [False, False, False,
                                                                       True, False]
    await call(app, "observe", {})
    for i in range(1, 4):
        assert "actions since" not in await call(app, "key", {"keys": f"f{i}", "why": "x"})


async def test_left_click_on_a_button_goes_through_uia_with_mouse_fallback(app, deps):
    calls = []

    def invoke(pt, name, pats):
        calls.append((name, pats))
        deps.capture.color = "black" if deps.capture.color == "white" else "white"  # it worked
        return "uia:invoke"
    deps.background_act = invoke
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save"})
    assert r.startswith("ok:") and "uia:invoke" in r, r
    assert calls == [("Save", frozenset({"invoke"}))] and deps.inputs.calls == []
    # Invoke accepted but nothing moved on screen (Tk buttons): the mouse clicks too.
    deps.background_act = lambda pt, name, pats: "uia:invoke"
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save"})
    assert "Invoke had no visible effect, so the mouse clicked" in r, r
    assert [c[0] for c in deps.inputs.calls] == ["click"]
    deps.inputs.calls.clear()
    # Where Invoke has proven itself, an invisible effect is trusted: no second press.
    for _ in range(6):
        app._deskreins._bandit.update("notepad.exe", "Button", "click", "uia", True)
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save"})
    assert "no visible effect" not in r and deps.inputs.calls == [], r
    # UIA could not do it: the mouse clicks instead, in the same action.
    deps.background_act = lambda pt, name, pats: None
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save"})
    assert r.startswith("ok:") and [c[0] for c in deps.inputs.calls] == ["click"]
    # Right clicks, double clicks and coordinates always use the mouse.
    deps.background_act = lambda pt, name, pats: calls.append("unexpected") or "uia:invoke"
    for args in ({"target": 2, "button": "right"}, {"target": 2, "count": 2},
                 {"target": {"x": 5, "y": 5}}):
        await call(app, "observe", {})
        await call(app, "click", {**args, "why": "x"})
    assert "unexpected" not in calls


async def test_uia_click_backs_off_where_it_keeps_failing(app, deps):
    srv = app._deskreins
    for _ in range(4):
        srv._bandit.update("notepad.exe", "Button", "click", "uia", False)
    deps.background_act = lambda pt, name, pats: "uia:invoke"
    await call(app, "observe", {})
    await call(app, "click", {"target": 2, "why": "save"})
    assert [c[0] for c in deps.inputs.calls] == ["click"]  # learned: the mouse works here
    deps.cfg.uia_click = False
    srv._bandit = type(srv._bandit)()  # fresh history, but the setting is off
    await call(app, "observe", {})
    await call(app, "click", {"target": 2, "why": "save"})
    assert [c[0] for c in deps.inputs.calls] == ["click", "click"]


async def test_small_model_slips_seen_in_the_probe_are_repaired(app, deps):
    """Seen with qwen2.5 7B (bench/toolcall_probe.py): scroll without amount, and a batch drag
    whose targets came wrapped as {"type": "string", "value": ...}."""
    await call(app, "observe", {})
    r = await call(app, "scroll", {"direction": "down", "why": "see more"})
    assert r.startswith("ok: scrolled down 3"), r
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "drag", "from": {"type": "string", "value": "Save"},
         "to": {"type": "string", "value": "Password"}}]})
    assert r.startswith("ok: batch done"), r
    assert "step 1: read `from` as `start`" in r


async def test_drag_destination_as_target_and_path_wrapped_names(app, deps):
    """Seen in the second probe run: drag steps with source/target and {"path", "type"}."""
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "drag", "source": {"path": "Save", "type": "button"},
         "target": {"name": "Password"}}]})
    assert r.startswith("ok: batch done"), r
    assert "read `source` as `start`" in r and "read `target` as `end`" in r
    r = await call(app, "drag", {"from": {"x": 5, "y": 5}, "target": 2, "why": "x"})
    assert r.startswith("ok: dragged"), r


async def test_split_chords_are_joined(app, deps):
    """Seen in the probe: batch key steps as {"key", "modifiers"} or {"down", "up"}."""
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "key", "key": "l", "modifiers": ["ctrl"]},
        {"tool": "key", "down": "enter", "up": "enter"}]})
    assert r.startswith("ok: batch done, 2/2"), r
    assert "pressed ctrl+l" in r and "pressed enter" in r


def _with_search_field(deps):
    from tests.test_server import PWD, SAVE

    from deskreins.uia import Snapshot
    search = Element(4, "Search", "Edit", (300, 10, 500, 30), frozenset({"value"}), False, True, 5)

    def snap(window, max_elements=300, timeout_s=2.0):
        s = Snapshot([PWD, SAVE, search])
        s.partial = None
        return s
    deps.snapshot = snap


async def test_type_into_an_empty_field_goes_through_uia_with_keyboard_fallback(app, deps):
    _with_search_field(deps)
    sets = []
    deps.set_value = lambda pt, name, text: (sets.append((name, text)), ("ok", text))[1]
    deps.focus_info = ("Edit", "Search", "", False)
    await call(app, "observe", {})
    r = await call(app, "type", {"text": "olá mundo", "target": 4, "why": "search"})
    assert r.startswith("ok: typed 9 chars") and "uia:value" in r, r
    assert sets == [("Search", "olá mundo")]
    kinds = [c[0] for c in deps.inputs.calls]
    assert kinds == ["click", "press"] and "type" not in kinds  # focus, then caret to the end
    # A field that already holds text: typing inserts at the caret, so the keyboard types.
    deps.inputs.calls.clear()
    deps.focus_info = ("Edit", "Search", "abc", False)
    await call(app, "observe", {})
    await call(app, "type", {"text": "x", "target": 4, "why": "x"})
    assert [c[0] for c in deps.inputs.calls] == ["click", "type"] and len(sets) == 1
    # Line breaks keep the keyboard (Enter means something); so does a UIA failure.
    for text, setter in (("a\nb", deps.set_value), ("abc", lambda pt, name, t: None)):
        deps.inputs.calls.clear()
        deps.set_value = setter
        deps.focus_info = ("Edit", "Search", "", False)
        await call(app, "observe", {})
        r = await call(app, "type", {"text": text, "target": 4, "why": "x"})
        assert r.startswith("ok:") and [c[0] for c in deps.inputs.calls] == ["click", "type"], r
    assert len(sets) == 1
    # Turned off in the config: always the keyboard.
    deps.cfg.uia_type = False
    deps.set_value = lambda pt, name, t: sets.append("unexpected") or ("ok", t)
    await call(app, "observe", {})
    await call(app, "type", {"text": "abc", "target": 4, "why": "x"})
    assert "unexpected" not in sets


async def test_waits_and_batches_report_progress_to_clients_that_ask(app, deps, monkeypatch):
    from mcp.shared.memory import create_connected_server_and_client_session

    from deskreins import server as server_mod
    monkeypatch.setattr(server_mod, "_PROGRESS_EVERY_S", 0.0)
    seen = []

    async def on_progress(done, total, message):
        seen.append((done, total, message))

    async with create_connected_server_and_client_session(app._mcp_server) as client:
        res = await client.call_tool("wait", {"seconds": 1, "why": "x"},
                                     progress_callback=on_progress)
        assert res.content[0].text.startswith("ok: waited 1 s")
        assert seen and seen[-1][1] == 1.0 and "waited" in seen[-1][2]
        seen.clear()
        res = await client.call_tool("batch", {"why": "x", "steps": [
            {"tool": "wait", "seconds": 0}, {"tool": "wait", "seconds": 0}]},
            progress_callback=on_progress)
        assert res.content[0].text.startswith("ok: batch done, 2/2")
        assert [m for _, _, m in seen][:2] == ["step 1/2: wait", "step 2/2: wait"]
        seen.clear()
        await client.call_tool("wait", {"seconds": 1, "why": "x"})  # no token: nothing sent
        assert seen == []


async def test_text_heavy_tools_ask_claude_code_to_keep_their_text_inline(app):
    tools = {t.name: t for t in await app.list_tools()}
    for name in ("observe", "session_report", "app_guide", "batch"):
        assert (tools[name].meta or {}).get("anthropic/maxResultSizeChars") == 200_000, name
    assert not (tools["click"].meta or {}).get("anthropic/maxResultSizeChars")



async def test_a_terminal_in_front_puts_a_risk_line_in_the_result(app, deps):
    from tests.test_server import NOTEPAD

    from deskreins.windows import WindowInfo
    await call(app, "observe", {})
    r = await call(app, "key", {"keys": "ctrl+s", "why": "save"})
    assert "risk:" not in r
    shell = WindowInfo(77, "Windows PowerShell", "powershell.exe", 77, NOTEPAD.rect, False, 0)
    deps.wins.fg = shell
    await call(app, "observe", {})
    r = await call(app, "key", {"keys": "ctrl+s", "why": "save"})
    assert "risk: a terminal or the Run box is in front" in r, r
    deps.wins.fg = WindowInfo(78, "Executar", "explorer.exe", 78, NOTEPAD.rect, False, 0)
    await call(app, "observe", {})
    assert "risk:" in await call(app, "key", {"keys": "ctrl+s", "why": "save"})


async def test_a_long_batch_pauses_before_clients_time_out(app, deps, monkeypatch):
    from deskreins import server as server_mod
    monkeypatch.setattr(server_mod, "_BATCH_BUDGET_S", 0.5)
    clock = [0.0]
    deps.sleep = lambda sec: clock.__setitem__(0, clock[0] + sec)
    monkeypatch.setattr(server_mod.time, "monotonic", lambda: clock[0])
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "wait", "seconds": 1}, {"tool": "wait", "seconds": 1},
        {"tool": "wait", "seconds": 1}]})
    assert r.startswith("ok: batch paused after 1/3 steps"), r
    assert "steps from 2 (wait) did not run" in r
