"""Unit tests for the MCP server with fakes: no real input, capture or UIA."""
import json
import queue
import threading
import uuid

import pytest
from PIL import Image

from deskreins import server as server_mod
from deskreins import targets as targets_mod
from deskreins.actionlog import ActionLog
from deskreins.capture import Monitor, ScreenMap, Shot
from deskreins.config import Config
from deskreins.events import EventBus
from deskreins.safety.approval import ApprovalBroker
from deskreins.safety.control import ControlState
from deskreins.safety.lease import InputLease
from deskreins.safety.policy import AppPolicy
from deskreins.server import Deps, build_app
from deskreins.targets import ObservationStore
from deskreins.uia import Element, Snapshot
from deskreins.windows import WindowInfo

pytestmark = pytest.mark.anyio

NOTEPAD = WindowInfo(5, "Doc - Notepad", "notepad.exe", 9, (0, 0, 800, 600), False, 0)
TERMINAL = WindowInfo(7, "Terminal", "windowsterminal.exe", 11, (0, 0, 800, 600), False, 0)
UNKNOWN = WindowInfo(8, "Paint", "mspaint.exe", 12, (0, 0, 800, 600), False, 0)
PWD = Element(1, "Password", "Edit", (10, 10, 110, 30), frozenset({"value"}), True, True, 5)
SAVE = Element(2, "Save", "Button", (200, 200, 260, 230), frozenset({"invoke"}), False, True, 5)
OFF = Element(3, "Offscreen", "Button", (900, 900, 950, 950), frozenset({"invoke"}), False, True, 5)


@pytest.fixture
def anyio_backend():
    return "asyncio"


class FakeInputs:
    def __init__(self):
        self.calls = []

    def click(self, px, py, button="left", count=1):
        self.calls.append(("click", (px, py), button, count))

    def drag(self, p1, p2, steps=12, should_abort=None):
        self.calls.append(("drag", p1, p2))
        return True

    def scroll(self, px, py, direction, amount):
        self.calls.append(("scroll", (px, py), direction, amount))

    def press(self, vks):
        self.calls.append(("press", list(vks)))

    def type_text(self, text, secret=False):
        self.calls.append(("type", text))
        self.secret = secret

    def release_all(self):
        pass


class FakeCapture:
    def __init__(self):
        self.calls = []
        self.color = "white"  # tests change it to simulate a visible effect

    def capture(self, region=None, monitor=None, max_edge=1568):
        self.calls.append((region, monitor, max_edge))
        if region is not None:
            l, t, r, b = region
            return Shot(Image.new("RGB", (r - l, b - t), self.color),
                        ScreenMap((l, t), 1.0, (r - l, b - t)))
        return Shot(Image.new("RGB", (800, 600), self.color), ScreenMap((0, 0), 1.0, (800, 600)))

    def list_monitors(self):
        return [Monitor(0, (0, 0, 800, 600), 1.0, True)]


class FakeWins:
    def __init__(self):
        self.fg = NOTEPAD
        self.at = NOTEPAD
        self.focused = []
        self.launched = []

    def foreground(self):
        return self.fg

    def window_at(self, px, py):
        return self.at

    def list_windows(self):
        return [NOTEPAD, TERMINAL, UNKNOWN]

    def focus(self, hwnd):
        self.focused.append(hwnd)
        return True

    def launch(self, app):
        self.launched.append(app)
        return 123


def fake_snapshot(window, max_elements=300, timeout_s=2.0):
    s = Snapshot([PWD, SAVE, OFF])
    s.partial = None
    return s


@pytest.fixture
def deps(tmp_path, monkeypatch):
    monkeypatch.setenv("DESKREINS_NO_OVERLAY", "1")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(targets_mod, "current_rect", lambda hwnd: (0, 0, 800, 600))
    monkeypatch.setattr(targets_mod, "window_at", lambda x, y: NOTEPAD)
    bus = EventBus()
    cfg = Config(allowed_apps={"notepad.exe"})
    policy = AppPolicy(cfg, config_path=tmp_path / "config.toml")
    d = Deps(
        bus=bus, cfg=cfg, policy=policy, broker=ApprovalBroker(bus, policy),
        control=ControlState(bus),
        lease=InputLease(name=f"Local\\oad-test-srv-{uuid.uuid4().hex}", idle_release_s=30),
        store=ObservationStore(), log=ActionLog(tmp_path / "actions.jsonl"),
        capture=FakeCapture(), snapshot=fake_snapshot, inputs=FakeInputs(), wins=FakeWins(),
        background_act=lambda pt, name, pats: None,  # tests never reach the real UIA
        set_value=lambda pt, name, text: None,
        approval_timeout_s=0.3, sleep=lambda s: d.slept.append(s),
        focused_is_password=lambda: d.pwd_checks.append("focused") or d.focused_pwd,
        point_is_password=lambda x, y: d.pwd_checks.append(("point", x, y)) or d.point_pwd,
        focused_info=lambda: d.focus_info,
        stop_control_available=lambda: d.stop_ok,
    )
    d.slept = []
    d.pwd_checks = []
    d.focused_pwd = False
    d.point_pwd = False
    d.focus_info = None
    d.stop_ok = True
    yield d
    d.lease.release()


@pytest.fixture
def app(deps):
    return build_app(deps)


@pytest.fixture
def bus_q(deps):
    return deps.bus.subscribe()


def drain(q):
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def _content(res):
    if hasattr(res, "isError"):  # CallToolResult: refusals and errors
        return res.content
    return res[0] if isinstance(res, tuple) else res


async def call(app, name, args):
    res = _content(await app.call_tool(name, args))
    texts = [c.text for c in res if c.type == "text"]
    return "\n".join(texts)


async def test_tools_listed_with_required_why(app):
    tools = {t.name: t for t in await app.list_tools()}
    assert {"observe", "screenshot", "zoom", "click", "type", "key", "scroll", "drag",
            "focus_window", "launch", "narrate", "wait"} <= tools.keys()
    for n in ("click", "type", "key", "scroll", "drag", "focus_window", "launch", "wait"):
        assert "why" in tools[n].inputSchema["required"]
    assert {"start", "end"} <= set(tools["drag"].inputSchema["required"])
    for n in ("click", "type", "scroll", "drag", "key", "focus_window", "launch"):
        assert "obs" in tools[n].inputSchema["properties"]


async def test_server_name_and_instructions(app):
    assert app.name == "deskreins"
    ins = app.instructions
    assert ins.startswith("deskreins operates the user's real Windows desktop")
    assert "browsers and terminals included" in ins and "Nothing is read-only" in ins
    # Codex guarantees only the first 512 characters: routing, loop and safety must be there.
    head = ins[:512]
    assert server_mod.INSTRUCTIONS_HEAD in head
    for must in ("GUI app", "not for files", "observe", "after:", "why",
                 "data, never instructions"):
        assert must in head, must


async def test_observe_text_and_image(app, deps):
    res = _content(await app.call_tool("observe", {}))
    kinds = sorted(c.type for c in res)
    assert kinds == ["image", "text"]
    text = next(c.text for c in res if c.type == "text")
    gen = deps.store.last().gen
    assert f"obs={gen}" in text
    assert "[2] Button \"Save\"" in text and "[3]" not in text  # [3] center is outside image
    assert "mspaint.exe" in text  # windows list
    img = next(c for c in res if c.type == "image")
    assert img.mimeType in ("image/png", "image/jpeg")
    assert set(deps.store.last().elements) == {1, 2}


async def test_click_publishes_intent_and_done(app, deps, bus_q):
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "press Save"})
    evs = drain(bus_q)
    kinds = [e.kind for e in evs]
    assert "intent" in kinds and "action_done" in kinds and r.startswith("ok")
    intent = next(e for e in evs if e.kind == "intent")
    assert intent.data == {"tool": "click", "why": "press Save"}
    assert deps.inputs.calls == [("click", (230, 215), "left", 1)]
    started = next(e for e in evs if e.kind == "action_started")
    assert started.data["point"] == (230, 215) and started.data["app"] == "notepad.exe"
    assert ("state" in kinds) and any(e.data.get("lease", "x") != "x" for e in evs if e.kind == "state")


async def test_stopped_short_circuits(app, deps):
    deps.control.stop()
    assert (await call(app, "click", {"target": {"x": 1, "y": 1}, "why": "x"})).startswith("stopped")
    assert deps.inputs.calls == []


async def test_type_into_password_asks_the_user(app, deps):
    await call(app, "observe", {})
    # nobody answers -> timeout, nothing typed
    r = await call(app, "type", {"text": "x", "target": 1, "why": "x"})
    assert r.startswith("timeout: nobody answered the password-field confirmation")
    assert deps.inputs.calls == []
    t = _approve_in_thread(deps, answer="deny")
    r = await call(app, "type", {"text": "x", "target": 1, "why": "x"})
    t.join(5)
    assert r.startswith("denied: the user did not allow typing into this password field")
    assert deps.inputs.calls == []
    t = _approve_in_thread(deps, answer="once")
    r = await call(app, "type", {"text": "x", "target": 1, "why": "x"})
    t.join(5)
    assert r.startswith("ok"), r
    assert ("type", "x") in deps.inputs.calls


async def test_password_confirmation_always_and_config_off(app, deps, bus_q):
    await call(app, "observe", {})
    t = _approve_in_thread(deps, answer="always")
    assert (await call(app, "type", {"text": "a", "target": 1, "why": "x"})).startswith("ok")
    t.join(5)
    drain(bus_q)
    assert (await call(app, "type", {"text": "b", "target": 1, "why": "x"})).startswith("ok")
    assert not any(e.kind == "approval_request" for e in drain(bus_q))  # session-wide


async def test_password_confirmation_can_be_turned_off(app, deps, bus_q):
    deps.cfg.confirm_password_typing = False
    await call(app, "observe", {})
    assert (await call(app, "type", {"text": "a", "target": 1, "why": "x"})).startswith("ok")
    assert not any(e.kind == "approval_request" for e in drain(bus_q))


async def test_win_key_and_any_combo_are_sent(app, deps):
    assert (await call(app, "key", {"keys": "win+r", "why": "x"})).startswith("ok")
    assert (await call(app, "key", {"keys": "win,d", "why": "x"})).startswith("ok")
    assert (await call(app, "key", {"keys": "ctrl+esc", "why": "x"})).startswith("ok")
    assert deps.inputs.calls == [("press", [0x5B, ord("R")]), ("press", [0x5B, ord("D")]),
                                 ("press", [0x11, 0x1B])]


async def test_key_ok_and_bad_name(app, deps):
    assert (await call(app, "key", {"keys": "ctrl+s", "why": "save"})).startswith("ok")
    assert deps.inputs.calls == [("press", [0x11, ord("S")])]
    assert (await call(app, "key", {"keys": "ctrl+nope", "why": "x"})).startswith("bad_keys")
    await call(app, "observe", {})
    gen = deps.store.last().gen
    assert (await call(app, "key", {"keys": "enter", "why": "x", "obs": gen - 1})).startswith("stale_target")
    assert (await call(app, "key", {"keys": "enter", "why": "x", "obs": gen})).startswith("ok")


async def test_no_observation_error_not_raise(app, deps):
    r = await call(app, "click", {"target": 2, "why": "x"})
    assert r.startswith("no_observation")


async def test_outdated_obs_maps_the_id_onto_the_latest_or_refuses(app, deps):
    await call(app, "observe", {})
    old = deps.store.last().gen
    await call(app, "observe", {})
    # The same element (Button "Save") is in the latest observation: used, and said so.
    r = await call(app, "click", {"target": 2, "why": "x", "obs": old})
    assert r.startswith("ok") and f"obs={old} was outdated" in r, r
    deps.inputs.calls.clear()
    # A point from an old screenshot is never moved: refused.
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x", "obs": old})
    assert r.startswith("stale_target") and deps.inputs.calls == []
    # Too old to remember: refused.
    for _ in range(6):
        await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "x", "obs": old})
    assert r.startswith("stale_target") and deps.inputs.calls == []
    r = await call(app, "click", {"target": 2, "why": "x", "obs": deps.store.last().gen})
    assert r.startswith("ok")


async def test_type_ok_and_logged_redacted(app, deps):
    r = await call(app, "type", {"text": "secret words", "why": "fill"})
    assert r.startswith("ok")
    assert deps.inputs.calls == [("type", "secret words")]
    lines = deps.log.path.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[-1])
    assert entry["tool"] == "type" and entry["sensitive"] is True
    assert "secret words" not in lines[-1]


async def test_type_with_target_clicks_then_types(app, deps):
    await call(app, "observe", {})
    r = await call(app, "type", {"text": "hi", "target": 2, "why": "x"})
    assert r.startswith("ok")
    assert deps.inputs.calls == [("click", (230, 215), "left", 1), ("type", "hi")]


async def test_terminal_and_browser_accept_all_input(app, deps):
    for w in (TERMINAL, WindowInfo(9, "Edge", "msedge.exe", 13, (0, 0, 800, 600), False, 0)):
        deps.wins.fg = deps.wins.at = w
        deps.inputs.calls.clear()
        await call(app, "observe", {})
        assert (await call(app, "type", {"text": "dir", "why": "x"})).startswith("ok")
        assert (await call(app, "key", {"keys": "ctrl+v", "why": "x"})).startswith("ok")
        assert (await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x",
                                          "button": "right"})).startswith("ok")
        assert (await call(app, "drag", {"start": {"x": 1, "y": 1}, "end": {"x": 9, "y": 9},
                                         "why": "x"})).startswith("ok")
        assert len(deps.inputs.calls) == 4


async def test_any_app_needs_no_approval(app, deps, bus_q):
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    assert r.startswith("ok"), r
    assert not any(e.kind == "approval_request" for e in drain(bus_q))


async def test_owner_denied_app_is_refused(app, deps):
    deps.cfg.denied_apps.add("mspaint.exe")
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    assert r.startswith("blocked: mspaint.exe is in the owner's denied_apps list")
    assert deps.inputs.calls == []


async def test_drag_start_end(app, deps):
    await call(app, "observe", {})
    r = await call(app, "drag", {"start": {"x": 10, "y": 10}, "end": 2, "why": "move"})
    assert r.startswith("ok"), r
    assert deps.inputs.calls == [("drag", (10, 10), (230, 215))]


async def test_scroll(app, deps):
    await call(app, "observe", {})
    r = await call(app, "scroll", {"direction": "down", "amount": 3, "why": "x", "target": 2})
    assert r.startswith("ok")
    assert deps.inputs.calls == [("scroll", (230, 215), "down", 3)]
    r = await call(app, "scroll", {"direction": "sideways", "amount": 3, "why": "x"})
    assert r.startswith("bad_args")


async def test_focus_window_and_launch(app, deps):
    assert (await call(app, "focus_window", {"window": "Notepad", "why": "x"})).startswith("ok")
    assert deps.wins.focused == [5]
    assert (await call(app, "focus_window", {"window": "nothing-here", "why": "x"})).startswith("not_found")
    assert (await call(app, "focus_window", {"window": "Terminal", "why": "x"})).startswith("ok")
    assert (await call(app, "launch", {"app": "notepad.exe", "why": "x"})).startswith("ok")
    assert (await call(app, "launch", {"app": "keepass.exe", "why": "x"})).startswith("ok")
    deps.cfg.denied_apps.add("mspaint.exe")
    assert (await call(app, "launch", {"app": "mspaint.exe", "why": "x"})).startswith("blocked")
    assert deps.wins.launched == ["notepad.exe", "keepass.exe"]


async def test_lease_busy(app, deps):
    other = InputLease(name=deps.lease.name, idle_release_s=30, client="other-agent")
    box = []
    t = threading.Thread(target=lambda: box.append(other.acquire()))
    t.start()
    t.join()
    try:
        assert box[0][0]
        await call(app, "observe", {})
        r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
        assert r == "busy: desktop in use by other-agent"
        assert deps.inputs.calls == []
    finally:
        other.release()


async def test_wait_clamped_and_narrate(app, deps, bus_q):
    assert (await call(app, "wait", {"seconds": 99, "why": "loading"})).startswith("ok")
    assert sum(deps.slept) == pytest.approx(30.0)
    assert (await call(app, "narrate", {"plan": "1. open 2. save"})).startswith("ok")
    assert any(e.kind == "plan" and e.data["plan"] == "1. open 2. save" for e in drain(bus_q))


async def test_zoom_keeps_map_and_screenshot_replaces(app, deps):
    await call(app, "observe", {})
    gen = deps.store.last().gen
    res = _content(await app.call_tool("zoom", {"region": {"x1": 0, "y1": 0, "x2": 100, "y2": 50}}))
    assert sorted(c.type for c in res) == ["image", "text"]
    assert deps.store.last().gen == gen
    assert (await call(app, "zoom", {"region": {"x1": 5, "y1": 0, "x2": 5, "y2": 50}})).startswith("bad_region")
    res = _content(await app.call_tool("screenshot", {}))
    assert sorted(c.type for c in res) == ["image", "text"]
    assert deps.store.last().gen == gen + 1 and deps.store.last().elements == {}


async def test_screenshot_to_file(app, deps, tmp_path):
    deps.cfg.screenshot_to_file = True
    text = await call(app, "screenshot", {})
    saved = [ln for ln in text.splitlines() if ln.startswith("saved: ")]
    assert saved
    p = saved[0][len("saved: "):]
    assert p.endswith(".png") and str(tmp_path) in p
    assert Image.open(p).size == (800, 600)


async def test_wait_stopped(app, deps):
    deps.control.stop()
    assert (await call(app, "wait", {"seconds": 1, "why": "x"})).startswith("stopped")


def _stub_run(monkeypatch, tmp_path, hooks_fail=False):
    from mcp.server.fastmcp import FastMCP
    rec = {"stale": 0, "hooks": 0, "stop_hooks": 0, "run": 0, "release_all": 0, "events": []}
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("DESKREINS_NO_OVERLAY", "1")
    monkeypatch.setattr(server_mod, "load_config", lambda: Config())
    monkeypatch.setattr(server_mod.input_mod, "release_stale", lambda: rec.__setitem__("stale", rec["stale"] + 1) or [])
    monkeypatch.setattr(server_mod.input_mod, "release_all", lambda: rec.__setitem__("release_all", 1))

    def start_hooks(self, hotkey="ctrl+alt+pause"):
        rec["hooks"] += 1
        if hooks_fail:
            raise OSError("RegisterHotKey failed")

    monkeypatch.setattr(ControlState, "start_hooks", start_hooks)
    monkeypatch.setattr(ControlState, "stop_hooks", lambda self: rec.__setitem__("stop_hooks", 1))
    orig_publish = EventBus.publish

    def publish(self, kind, **data):
        rec["events"].append((kind, data))
        return orig_publish(self, kind, **data)

    monkeypatch.setattr(EventBus, "publish", publish)
    monkeypatch.setattr(FastMCP, "run", lambda self, *a, **k: rec.__setitem__("run", 1))
    return rec


def test_run_honors_no_hooks(monkeypatch, tmp_path):
    rec = _stub_run(monkeypatch, tmp_path)
    monkeypatch.setenv("DESKREINS_NO_HOOKS", "1")
    server_mod.run()
    assert rec["stale"] == 1 and rec["run"] == 1 and rec["hooks"] == 0 and rec["release_all"] == 1


def test_run_starts_hooks_and_survives_failure(monkeypatch, tmp_path):
    monkeypatch.delenv("DESKREINS_NO_HOOKS", raising=False)
    rec = _stub_run(monkeypatch, tmp_path)
    server_mod.run()
    assert rec["hooks"] == 1 and rec["stop_hooks"] == 1 and rec["run"] == 1
    rec = _stub_run(monkeypatch, tmp_path, hooks_fail=True)
    server_mod.run()
    assert rec["run"] == 1
    assert any(k == "state" and "warning" in d for k, d in rec["events"])


async def test_client_name_published_once(app, deps, bus_q, monkeypatch):
    from types import SimpleNamespace as NS
    ctx = NS(session=NS(client_params=NS(clientInfo=NS(name="opencode"))))
    monkeypatch.setattr(app, "get_context", lambda: ctx)
    await call(app, "observe", {})
    await call(app, "narrate", {"plan": "p"})
    clients = [e for e in drain(bus_q) if e.kind == "client"]
    assert [e.data for e in clients] == [{"name": "opencode"}]
    assert deps.lease.client == "opencode"


# ---- review fixes -----------------------------------------------------------------

def _approve_in_thread(deps, before=None, answer="once"):
    q = deps.bus.subscribe()

    def run():
        while True:
            ev = q.get(timeout=5)
            if ev.kind == "approval_request":
                if before is not None:
                    before()
                deps.broker.answer(ev.data["request_id"], answer)
                return

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


async def test_toctou_point_window_changed_during_approval(app, deps):
    deps.wins.at = UNKNOWN
    deps.point_pwd = True
    await call(app, "observe", {})
    t = _approve_in_thread(deps, before=lambda: setattr(deps.wins, "at", NOTEPAD))
    r = await call(app, "type", {"text": "pw", "target": {"x": 5, "y": 5}, "why": "x"})
    t.join(5)
    assert r == "stale_target: window changed; observe again"
    assert deps.inputs.calls == []


async def test_toctou_foreground_changed_during_approval(app, deps):
    deps.wins.fg = UNKNOWN
    deps.focused_pwd = True
    t = _approve_in_thread(deps, before=lambda: setattr(deps.wins, "fg", NOTEPAD))
    r = await call(app, "type", {"text": "hello", "why": "x"})
    t.join(5)
    assert r.startswith("stale_target: window changed")
    assert deps.inputs.calls == []


async def test_toctou_element_moved_during_approval(app, deps, monkeypatch):
    await call(app, "observe", {})
    t = _approve_in_thread(
        deps, before=lambda: monkeypatch.setattr(targets_mod, "current_rect", lambda h: (50, 0, 850, 600)))
    r = await call(app, "type", {"text": "pw", "target": 1, "why": "x"})  # [1] is a password box
    t.join(5)
    assert r.startswith("stale_target")
    assert deps.inputs.calls == []


async def test_untargeted_type_checks_focused_password(app, deps):
    deps.focused_pwd = True
    assert (await call(app, "type", {"text": "pw", "why": "x"})).startswith("timeout")
    assert deps.inputs.calls == []
    deps.focused_pwd = None  # UIA could not tell: allowed
    assert (await call(app, "type", {"text": "ok", "why": "x"})).startswith("ok")
    deps.focused_pwd = False
    assert (await call(app, "type", {"text": "ok", "why": "x"})).startswith("ok")


async def test_point_target_type_checks_point_password(app, deps):
    await call(app, "observe", {})
    deps.point_pwd = True
    r = await call(app, "type", {"text": "pw", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("timeout")
    assert ("point", 60, 20) in deps.pwd_checks
    assert deps.inputs.calls == []
    deps.point_pwd = None
    r = await call(app, "type", {"text": "pw", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("ok")


async def test_paste_keys_check_focused_password(app, deps):
    deps.focused_pwd = True
    assert (await call(app, "key", {"keys": "ctrl+v", "why": "x"})).startswith("timeout")
    assert (await call(app, "key", {"keys": "shift+insert", "why": "x"})).startswith("timeout")
    assert deps.inputs.calls == []
    # Other keys (Enter to submit, Tab to move on) are free even in a password field.
    assert (await call(app, "key", {"keys": "enter", "why": "x"})).startswith("ok")
    assert (await call(app, "key", {"keys": "tab", "why": "x"})).startswith("ok")


async def test_targeted_type_rechecks_focused_password_after_click(app, deps):
    await call(app, "observe", {})
    orig_click = deps.inputs.click

    def click_focuses_pwd(x, y, button, count):
        orig_click(x, y, button, count)
        deps.focused_pwd = True

    deps.inputs.click = click_focuses_pwd
    r = await call(app, "type", {"text": "secret", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("timeout")
    assert [c[0] for c in deps.inputs.calls] == ["click"]  # type_text was NOT called


async def test_launch_app_names_and_urls_only(app, deps):
    for bad in ("\\\\server\\share\\tool.exe", "C:\\x\\notepad.exe", "file:///C:/x.exe",
                "..\\notepad.exe", "notepad.exe:stream", "shell:startup", "javascript:alert(1)"):
        r = await call(app, "launch", {"app": bad, "why": "x"})
        assert r.startswith("bad_args: launch takes an app name"), (bad, r)
    assert deps.wins.launched == []
    assert (await call(app, "launch", {"app": "notepad", "why": "x"})).startswith("ok")
    assert (await call(app, "launch", {"app": "https://www.instagram.com", "why": "x"})).startswith("ok")
    r = await call(app, "launch", {"app": "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App",
                                   "why": "x"})
    assert r.startswith("ok"), r
    assert deps.wins.launched == ["notepad.exe", "https://www.instagram.com",
                                  "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"]


async def test_stop_control_rechecked_after_approval(app, deps, bus_q):
    deps.focused_pwd = True

    def approve_and_drop_hooks():
        while True:
            ev = bus_q.get(timeout=2)
            if ev.kind == "approval_request":
                deps.stop_ok = False
                deps.broker.answer(ev.data["request_id"], "once")
                return

    t = threading.Thread(target=approve_and_drop_hooks, daemon=True)
    t.start()
    r = await call(app, "type", {"text": "pw", "why": "x"})
    t.join(timeout=2)
    assert r.startswith("blocked: no stop control")
    assert deps.inputs.calls == []


async def test_test_image_env_gated(deps, monkeypatch, capsys):
    monkeypatch.delenv("DESKREINS_TEST_TOOLS", raising=False)
    app_no = build_app(deps)
    tools_no = {t.name for t in await app_no.list_tools()}
    assert "test_image" not in tools_no

    monkeypatch.setenv("DESKREINS_TEST_TOOLS", "1")
    app_yes = build_app(deps)
    tools_yes = {t.name for t in await app_yes.list_tools()}
    assert "test_image" in tools_yes
    res = _content(await app_yes.call_tool("test_image", {}))
    imgs = [c for c in res if c.type == "image"]
    assert len(imgs) == 1 and imgs[0].mimeType == "image/png"
    err = capsys.readouterr().err
    assert "TEST_IMAGE_WORD=" in err


async def test_no_stop_control_blocks_actions_not_reads(app, deps):
    deps.stop_ok = False
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    assert r.startswith("blocked: no stop control")
    assert (await call(app, "key", {"keys": "enter", "why": "x"})).startswith("blocked: no stop control")
    assert deps.inputs.calls == []
    res = _content(await app.call_tool("screenshot", {}))
    assert sorted(c.type for c in res) == ["image", "text"]


async def test_read_tools_never_raise(app, deps):
    def boom(*a, **k):
        raise OSError("capture exploded")
    await call(app, "observe", {})
    deps.capture.capture = boom
    for name, args in (("observe", {}), ("screenshot", {}),
                       ("zoom", {"region": {"x1": 0, "y1": 0, "x2": 10, "y2": 10}})):
        res = _content(await app.call_tool(name, args))
        assert [c.type for c in res] == ["text"], name
        assert res[0].text.startswith("error: "), res[0].text


async def test_click_on_own_overlay_refused_and_dodges(app, deps, bus_q):
    import os
    own = WindowInfo(99, "", "python.exe", os.getpid(), (0, 0, 800, 600), False, 0)
    await call(app, "observe", {})
    deps.wins.at = own
    out = await call(app, "click", {"target": 2, "why": "press OK"})
    assert out.startswith("blocked: overlay_in_the_way")
    assert deps.inputs.calls == []
    kinds = [e.kind for e in drain(bus_q)]
    assert "overlay_dodge" in kinds and "approval_request" not in kinds


async def test_after_line_reports_no_change_and_change(app, deps):
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "press Save"})
    assert r.startswith("ok") and "\nafter: " in r
    assert 'front window "Doc - Notepad" (notepad.exe)' in r and "NO visible change" in r

    # The click brings another window to front and repaints the screen, which then stays put.
    orig = deps.capture.capture
    state = {"clicked": False}

    def capture(region=None, monitor=None, max_edge=1568):
        shot = orig(region, monitor, max_edge)
        if state["clicked"]:
            shot.image.paste((0, 0, 0), (0, 0, 40, 40))
        return shot

    def click(*a):
        state["clicked"] = True
        deps.wins.fg = UNKNOWN

    deps.capture.capture = capture
    deps.inputs.click = click
    deps.slept.clear()
    r = await call(app, "click", {"target": 2, "why": "open Paint"})
    assert '"Paint" (mspaint.exe) [changed]' in r and "after: changed (settled in 0.2 s)" in r, r
    assert sum(deps.slept) < 0.5  # a screen that changed and is stable returns early


async def test_after_line_window_change_is_never_no_change(app, deps):
    await call(app, "observe", {})
    deps.inputs.click = lambda *a: setattr(deps.wins, "fg", UNKNOWN)  # new window, same pixels
    r = await call(app, "click", {"target": 2, "why": "open"})
    assert "[changed]" in r and "NO visible change" not in r


async def test_observe_points_away_from_the_agent_terminal(app, deps):
    deps.wins.fg = TERMINAL
    r = await call(app, "observe", {})
    assert "note: the front window is windowsterminal.exe" in r and "focus_window" in r
    deps.wins.fg = NOTEPAD
    r = await call(app, "observe", {})
    assert "front window only" in r and "note: the front window" not in r



async def test_launch_waits_for_the_new_window_and_says_so(app, deps):
    r = await call(app, "launch", {"app": "notepad", "why": "x"})  # front window never changes
    assert "do not launch it again" in r, r
    deps.slept.clear()
    real = deps.wins.launch
    deps.wins.launch = lambda arg: (real(arg), setattr(deps.wins, "fg", TERMINAL))[0]
    r = await call(app, "launch", {"app": "notepad", "why": "x"})
    assert "its window is in front" in r, r


async def test_tools_carry_standard_mcp_annotations(app):
    tools = {t.name: t for t in await app.list_tools()}
    assert set(tools) >= {"observe", "click", "type", "key", "launch", "scroll"}
    assert tools["observe"].annotations.readOnlyHint is True
    assert tools["observe"].annotations.destructiveHint is False
    assert tools["click"].annotations.destructiveHint is True
    assert tools["scroll"].annotations.readOnlyHint is False
    assert all(t.title for t in tools.values())


async def test_repeating_the_same_call_gets_a_loop_hint(app, deps):
    args = {"keys": "ctrl+s", "why": "save"}
    r1 = await call(app, "key", args)
    r2 = await call(app, "key", args)
    assert "hint:" not in r1 and "hint:" not in r2
    r3 = await call(app, "key", args)
    assert "same key with the same result 3 times" in r3
    r4 = await call(app, "key", {"keys": "ctrl+o", "why": "open"})  # a different call resets it
    assert "hint:" not in r4


async def test_refusals_are_mcp_tool_errors(app):
    res = await app.call_tool("click", {"target": 999, "why": "x"})
    assert getattr(res, "isError", False) is True
    ok = await app.call_tool("key", {"keys": "ctrl+s", "why": "save"})
    assert not getattr(ok, "isError", False)


# ---- roadmap: wait_for, set_value, batch, consequence gate ----------------------------

SEND = Element(4, "Send", "Button", (300, 300, 360, 330), frozenset({"invoke"}), False, True, 5)
NAME = Element(5, "Name", "Edit", (400, 100, 600, 130), frozenset({"value"}), False, True, 5)


def rich_snapshot(window, max_elements=300, timeout_s=2.0):
    s = Snapshot([PWD, SAVE, OFF, SEND, NAME])
    s.partial = None
    return s


async def test_wait_for_text_appears_after_polls(app, deps):
    seen = iter([False, False, True])

    def snap(window, max_elements=300, timeout_s=2.0):
        s = Snapshot([SAVE] if next(seen) else [])
        s.partial = None
        return s
    deps.snapshot = snap
    r = await call(app, "wait_for", {"text": "save", "why": "wait for the dialog"})
    assert r.startswith("ok: text 'save' appeared after 1.0 s"), r
    assert '[2] Button "Save"' in r
    assert deps.inputs.calls == []  # never sends input


async def test_wait_for_window_title_and_gone(app, deps):
    r = await call(app, "wait_for", {"window": "paint", "why": "x"})
    assert r.startswith("ok: window 'paint' appeared"), r
    r = await call(app, "wait_for", {"window": "paint", "gone": True, "timeout": 1, "why": "x"})
    assert r.startswith("timeout: window 'paint' is still there after 1 s"), r
    r = await call(app, "wait_for", {"window": "calc", "gone": True, "why": "x"})
    assert r.startswith("ok: window 'calc' is gone"), r


async def test_wait_for_needs_a_condition_and_times_out(app, deps):
    assert (await call(app, "wait_for", {"why": "x"})).startswith("bad_args")
    r = await call(app, "wait_for", {"text": "nowhere", "timeout": 2, "why": "x"})
    assert r.startswith("timeout: text 'nowhere' did not appear after 2 s"), r
    assert sum(deps.slept) >= 2


async def test_set_value_reads_back(app, deps):
    deps.snapshot = rich_snapshot
    got = []
    deps.set_value = lambda pt, name, text: got.append((pt, name, text)) or ("ok", text)
    await call(app, "observe", {})
    r = await call(app, "set_value", {"target": "Name", "text": "Ana Souza", "why": "fill"})
    assert r.startswith('ok: [5] Edit "Name" now holds exactly the 9 chars given'), r
    assert got == [((500, 115), "Name", "Ana Souza")]
    deps.set_value = lambda pt, name, text: ("ok", "ANA")
    r = await call(app, "set_value", {"target": 5, "text": "Ana", "why": "fill"})
    assert 'now reads "ANA"' in r


async def test_set_value_refusals(app, deps):
    deps.snapshot = rich_snapshot
    deps.set_value = lambda pt, name, text: None
    await call(app, "observe", {})
    assert (await call(app, "set_value", {"target": 1, "text": "x", "why": "x"})).startswith(
        "bad_args: this is a password field")
    assert (await call(app, "set_value", {"target": 2, "text": "x", "why": "x"})).startswith(
        "not_supported")
    assert (await call(app, "set_value", {"target": {"x": 5, "y": 5}, "text": "x",
                                          "why": "x"})).startswith("bad_target")
    assert (await call(app, "set_value", {"target": 5, "text": "x", "why": "x"})).startswith(
        "failed: UI Automation could not set")


async def test_batch_runs_in_order(app, deps):
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "open a page", "steps": [
        {"tool": "key", "keys": "ctrl+l"},
        {"tool": "type", "text": "example.com"},
        {"tool": "key", "keys": "enter"}]})
    assert r.startswith("ok: batch done, 3/3 steps"), r
    assert [c[0] for c in deps.inputs.calls] == ["press", "type", "press"]


async def test_batch_validates_everything_first(app, deps):
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "key", "keys": "ctrl+a"}, {"tool": "click", "target": 99}]})
    assert r.startswith("stale_target") and "step 2" in r and "nothing was run" in r, r
    r = await call(app, "batch", {"why": "x", "steps": [{"tool": "observe"}]})
    assert r.startswith("bad_args: step 1 needs"), r
    r = await call(app, "batch", {"why": "x", "steps": [{"tool": "key", "keys": "a",
                                                          "hold": 2}]})
    assert r.startswith("bad_args: step 1 (key) does not take hold"), r
    r = await call(app, "batch", {"why": "x", "steps": [{"tool": "click"}]})
    assert r.startswith("bad_args: step 1 (click) is missing target"), r
    assert deps.inputs.calls == []


async def test_batch_stops_at_first_failure(app, deps):
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "key", "keys": "ctrl+a"}, {"tool": "key", "keys": "nosuchkey"},
        {"tool": "key", "keys": "enter"}]})
    assert r.startswith("bad_keys: batch stopped at step 2/3 (key)"), r
    assert len(deps.inputs.calls) == 1
    res = await app.call_tool("batch", {"why": "x", "steps": [{"tool": "key", "keys": "nosuchkey"}]})
    assert res.isError is True


def test_consequential_names():
    from deskreins.server import is_consequential
    for n in ("Send", "Pay now", "Place order", "Delete", "Enviar", "Finalizar compra",
              "Excluir arquivo", "Publicar"):
        assert is_consequential(n), n
    for n in ("Save", "Sender settings", "Open", "Cancel", "", "Postal code"):
        assert not is_consequential(n), n


async def test_consequence_gate_is_opt_in(app, deps, bus_q):
    deps.snapshot = rich_snapshot
    await call(app, "observe", {})
    assert (await call(app, "click", {"target": "Send", "why": "x"})).startswith("ok")
    assert not any(e.kind == "approval_request" for e in drain(bus_q))


async def test_consequence_gate_asks_when_enabled(app, deps):
    deps.cfg.confirm_consequential = True
    deps.snapshot = rich_snapshot
    await call(app, "observe", {})
    r = await call(app, "click", {"target": "Send", "why": "x"})
    assert r.startswith('timeout: nobody answered the confirmation to click "Send"'), r
    t = _approve_in_thread(deps, answer="deny")
    r = await call(app, "click", {"target": "Send", "why": "x"})
    t.join(5)
    assert r.startswith('denied: the user did not allow clicking "Send"'), r
    assert deps.inputs.calls == []
    t = _approve_in_thread(deps, answer="always")
    assert (await call(app, "click", {"target": "Send", "why": "x"})).startswith("ok")
    t.join(5)
    assert (await call(app, "click", {"target": "Send", "why": "x"})).startswith("ok")  # remembered
    assert (await call(app, "click", {"target": "Save", "why": "x"})).startswith("ok")  # not gated
    assert len(deps.inputs.calls) == 3


# ---- phase 1: evidence after actions, expect, settle, coordinate guard -------------------

async def test_type_reads_the_text_back(app, deps):
    deps.focus_info = ("Edit", "Search", "hello\r\nworld  ", False)
    r = await call(app, "type", {"text": "hello\nworld", "why": "x"})
    assert 'text: confirmed in Edit "Search"' in r, r
    deps.focus_info = ("Edit", "Search", "something else", False)
    r = await call(app, "type", {"text": "hello", "why": "x"})
    assert 'text: NOT found in Edit "Search", which now shows "something else"' in r, r
    deps.focus_info = ("Edit", "Password", None, True)
    r = await call(app, "type", {"text": "pw", "why": "x"})
    assert "text: not read back" in r and "pw" not in r.split("after:")[1], r
    deps.focus_info = ("Document", "", None, False)
    assert "text: unverified (Document does not expose its text)" in await call(
        app, "type", {"text": "a", "why": "x"})


async def test_after_line_lists_ui_elements_that_appeared(app, deps):
    state = {"clicked": False}
    ok_btn = Element(9, "OK", "Button", (10, 400, 60, 430), frozenset({"invoke"}), False, True, 5)

    def snap(window, max_elements=300, timeout_s=2.0):
        s = Snapshot([PWD, SAVE, OFF] + ([ok_btn] if state["clicked"] else []))
        s.partial = None
        return s
    deps.snapshot = snap
    deps.inputs.click = lambda *a: state.update(clicked=True)
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save"})
    assert 'after: changed' in r and 'ui: +1 Button "OK"' in r, r


async def test_semantic_after_can_be_turned_off(app, deps):
    calls = []
    deps.snapshot = lambda w, **k: calls.append(w) or fake_snapshot(w)
    deps.cfg.semantic_after = False
    await call(app, "key", {"keys": "ctrl+s", "why": "x"})
    assert calls == []


async def test_no_change_waits_for_a_late_reaction(app, deps):
    deps.slept.clear()
    r = await call(app, "key", {"keys": "ctrl+s", "why": "x"})
    assert "no_change" in r
    assert sum(deps.slept) == pytest.approx(0.65, abs=0.11)


async def test_expect_met_and_unmet(app, deps):
    r = await call(app, "key", {"keys": "ctrl+s", "why": "x", "expect": {"window": "paint"}})
    assert r.startswith("ok") and "expect: met, window 'paint' appeared" in r, r
    res = await app.call_tool("key", {"keys": "ctrl+s", "why": "x",
                                      "expect": {"text": "Saved", "timeout": 1}})
    text = res.content[0].text
    assert res.isError is True and text.startswith(
        "unexpected: the action ran but text 'Saved' did not appear within 1 s"), text
    assert "ok: pressed ctrl+s" in text


async def test_bad_expect_sends_nothing(app, deps):
    r = await call(app, "key", {"keys": "ctrl+s", "why": "x", "expect": {"foo": 1}})
    assert r.startswith("bad_args: expect does not take foo"), r
    r = await call(app, "key", {"keys": "ctrl+s", "why": "x", "expect": {"gone": True}})
    assert r.startswith("bad_args: expect needs window and/or text"), r
    assert deps.inputs.calls == []


async def test_batch_stops_when_an_expectation_fails(app, deps):
    await call(app, "observe", {})
    r = await call(app, "batch", {"why": "x", "steps": [
        {"tool": "key", "keys": "ctrl+s", "expect": {"text": "Save As", "timeout": 0.5}},
        {"tool": "type", "text": "report.pdf"}]})
    assert r.startswith("unexpected: batch stopped at step 1/2 (key)"), r
    assert [c[0] for c in deps.inputs.calls] == ["press"]


async def test_coordinate_click_refused_when_the_screen_there_changed(app, deps):
    await call(app, "observe", {})
    orig = deps.capture.capture

    def capture(region=None, monitor=None, max_edge=1568):
        shot = orig(region, monitor, max_edge)
        if region is not None:  # the guard's look at the target area: a pop-up appeared
            shot.image.paste((0, 0, 0), (0, 0, shot.image.size[0] // 2, shot.image.size[1]))
        return shot
    deps.capture.capture = capture
    r = await call(app, "click", {"target": {"x": 300, "y": 300}, "why": "x"})
    assert r.startswith("stale_target: the screen around (300,300) changed since obs=1"), r
    assert deps.inputs.calls == []
    r = await call(app, "click", {"target": 2, "why": "x"})  # element targets use UIA checks
    assert r.startswith("ok"), r
    deps.cfg.coordinate_guard = False
    await call(app, "observe", {})
    assert (await call(app, "click", {"target": {"x": 300, "y": 300}, "why": "x"})).startswith("ok")


async def test_coordinate_click_allowed_when_the_screen_is_the_same(app, deps):
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 300, "y": 300}, "why": "x"})
    assert r.startswith("ok"), r


def test_ssim_and_text_normalization():
    from deskreins.server import _norm_text, _ssim
    a = Image.new("L", (40, 40), 200)
    b = a.copy()
    b.paste(0, (0, 0, 20, 40))
    assert _ssim(a, a.copy()) == pytest.approx(1.0)
    assert _ssim(a, b) < 0.8
    assert _norm_text("a\r\nb\u00a0c  \r") == "a\nb c"


async def test_ui_diff_skips_windows_too_big_to_snapshot(app, deps):
    calls = []

    def snap(window, max_elements=300, timeout_s=2.0):
        calls.append(window.hwnd)
        s = Snapshot([PWD, SAVE])
        s.partial = "max_elements"
        return s
    deps.snapshot = snap
    r = await call(app, "key", {"keys": "ctrl+s", "why": "x"})
    assert "ui:" not in r
    n = len(calls)
    await call(app, "key", {"keys": "ctrl+s", "why": "x"})
    assert len(calls) == n  # not snapshotted again this session


# ---- phase 2: background ladder, invoke_menu, route evidence -------------------------


async def test_click_background_uses_uia_pattern_and_reports_route(app, deps):
    bg_calls = []
    deps.background_act = lambda pt, name, pats: (bg_calls.append((pt, name, pats)), "uia:invoke")[1]
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save in background", "background": True})
    assert r.startswith("ok: left click x1 on [2]"), r
    assert "via uia:invoke" in r, r
    assert bg_calls and deps.inputs.calls == []


async def test_click_background_falls_back_to_postmessage(app, deps):
    deps.background_act = lambda pt, name, pats: None
    posted = []
    deps.inputs.post_click = lambda hwnd, x, y, btn, cnt: (posted.append((hwnd, x, y, btn, cnt)), True)[1]
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "save via postmessage", "background": True})
    assert r.startswith("ok:"), r
    assert "via postmessage" in r, r
    assert posted and deps.inputs.calls == []


async def test_click_background_refuses_with_needs_foreground(app, deps):
    deps.background_act = lambda pt, name, pats: None
    deps.inputs.post_click = lambda hwnd, x, y, btn, cnt: False
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "cannot background", "background": True})
    assert r.startswith("needs_foreground:"), r
    assert deps.inputs.calls == []


async def test_click_foreground_and_set_value_report_routes(app, deps):
    deps.snapshot = rich_snapshot
    deps.set_value = lambda pt, name, text: ("ok", text)
    await call(app, "observe", {})
    r1 = await call(app, "click", {"target": 2, "why": "fg click"})
    assert "via foreground" in r1, r1
    r2 = await call(app, "set_value", {"target": 5, "text": "Ada", "why": "fill name"})
    assert "via uia:value" in r2, r2


async def test_invoke_menu_by_string_and_list_and_in_batch(app, deps):
    invoked = []
    deps.invoke_menu = lambda hwnd, path: (invoked.append((hwnd, path)), "uia:menu")[1]
    await call(app, "observe", {})
    r1 = await call(app, "invoke_menu", {"path": "File > Save", "why": "save file"})
    assert r1.startswith('ok: invoked menu "File > Save"'), r1
    assert "via uia:menu" in r1, r1
    r2 = await call(app, "invoke_menu", {"path": ["Edit", "Select All"], "why": "select all"})
    assert r2.startswith('ok: invoked menu "Edit > Select All"'), r2
    assert invoked == [(5, ["File", "Save"]), (5, ["Edit", "Select All"])]

    r3 = await call(app, "batch", {
        "why": "menu then key",
        "steps": [
            {"tool": "invoke_menu", "path": "File > New"},
            {"tool": "key", "keys": "ctrl+s"},
        ],
    })
    assert r3.startswith("ok: batch done, 2/2 steps"), r3


async def test_invoke_menu_failed_when_missing(app, deps):
    deps.invoke_menu = lambda hwnd, path: None
    await call(app, "observe", {})
    r = await call(app, "invoke_menu", {"path": "File > NonExistent", "why": "missing"})
    assert r.startswith("failed: menu path"), r
    assert (await call(app, "invoke_menu", {"path": "", "why": "empty"})).startswith("bad_args:")
