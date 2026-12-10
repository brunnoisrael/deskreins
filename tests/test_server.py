"""Unit tests for the MCP server with fakes: no real input, capture or UIA."""
import json
import queue
import threading
import uuid

import pytest
from PIL import Image

from openagi_desktop import server as server_mod
from openagi_desktop import targets as targets_mod
from openagi_desktop.actionlog import ActionLog
from openagi_desktop.capture import Monitor, ScreenMap, Shot
from openagi_desktop.config import Config
from openagi_desktop.events import EventBus
from openagi_desktop.safety import policy as policy_mod
from openagi_desktop.safety.approval import ApprovalBroker
from openagi_desktop.safety.control import ControlState
from openagi_desktop.safety.lease import InputLease
from openagi_desktop.safety.policy import AppPolicy
from openagi_desktop.server import Deps, build_app
from openagi_desktop.targets import ObservationStore
from openagi_desktop.uia import Element, Snapshot
from openagi_desktop.windows import WindowInfo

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

    def type_text(self, text):
        self.calls.append(("type", text))

    def release_all(self):
        pass


class FakeCapture:
    def __init__(self):
        self.calls = []

    def capture(self, region=None, monitor=None, max_edge=1568):
        self.calls.append((region, monitor, max_edge))
        if region is not None:
            l, t, r, b = region
            return Shot(Image.new("RGB", (r - l, b - t), "white"), ScreenMap((l, t), 1.0, (r - l, b - t)))
        return Shot(Image.new("RGB", (800, 600), "white"), ScreenMap((0, 0), 1.0, (800, 600)))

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
    monkeypatch.setenv("OPENAGI_NO_OVERLAY", "1")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(policy_mod, "_window_class", lambda hwnd: "Notepad")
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
        approval_timeout_s=0.3, sleep=lambda s: d.slept.append(s),
        focused_is_password=lambda: d.pwd_checks.append("focused") or d.focused_pwd,
        point_is_password=lambda x, y: d.pwd_checks.append(("point", x, y)) or d.point_pwd,
        stop_control_available=lambda: d.stop_ok,
    )
    d.slept = []
    d.pwd_checks = []
    d.focused_pwd = False
    d.point_pwd = False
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
    assert app.name == "openagi-desktop"
    assert app.instructions.startswith("Call observe first.")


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


async def test_type_into_password_refused(app, deps):
    await call(app, "observe", {})
    assert (await call(app, "type", {"text": "x", "target": 1, "why": "x"})).startswith("blocked: password")
    assert deps.inputs.calls == []


async def test_forbidden_win_key(app, deps):
    assert (await call(app, "key", {"keys": "win+r", "why": "x"})).startswith("forbidden_keys")
    assert (await call(app, "key", {"keys": "ctrl+esc", "why": "x"})).startswith("forbidden_keys")
    assert deps.inputs.calls == []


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


async def test_stale_obs_generation_refused(app, deps):
    await call(app, "observe", {})
    old = deps.store.last().gen
    await call(app, "observe", {})
    r = await call(app, "click", {"target": 2, "why": "x", "obs": old})
    assert r.startswith("stale_target")
    assert deps.inputs.calls == []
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


async def test_click_only_app_blocks_type_allows_click(app, deps):
    deps.wins.fg = TERMINAL
    deps.wins.at = TERMINAL
    assert (await call(app, "type", {"text": "dir", "why": "x"})).startswith("blocked: click_only")
    await call(app, "observe", {})
    assert (await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})).startswith("ok")


async def test_unknown_app_approval_once(app, deps):
    deps.wins.at = UNKNOWN
    q = deps.bus.subscribe()

    def answer():
        while True:
            ev = q.get(timeout=5)
            if ev.kind == "approval_request":
                deps.broker.answer(ev.data["request_id"], "once")
                return

    t = threading.Thread(target=answer, daemon=True)
    t.start()
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    t.join(5)
    assert r.startswith("ok"), r


async def test_unknown_app_timeout_and_deny(app, deps):
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    assert r.startswith("timeout")
    deps.policy.deny("mspaint.exe")
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    assert r.startswith("blocked: denied")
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
    assert (await call(app, "focus_window", {"window": "Terminal", "why": "x"})).startswith("ok")  # click_only may focus
    assert (await call(app, "launch", {"app": "notepad.exe", "why": "x"})).startswith("ok")
    assert deps.wins.launched == ["notepad.exe"]
    assert (await call(app, "launch", {"app": "keepass.exe", "why": "x"})).startswith("blocked: denied")
    assert (await call(app, "launch", {"app": "mspaint.exe", "why": "x"})).startswith("timeout")
    assert deps.wins.launched == ["notepad.exe"]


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
    monkeypatch.setenv("OPENAGI_NO_OVERLAY", "1")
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
    monkeypatch.setenv("OPENAGI_NO_HOOKS", "1")
    server_mod.run()
    assert rec["stale"] == 1 and rec["run"] == 1 and rec["hooks"] == 0 and rec["release_all"] == 1


def test_run_starts_hooks_and_survives_failure(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAGI_NO_HOOKS", raising=False)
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
    await call(app, "observe", {})
    t = _approve_in_thread(deps, before=lambda: setattr(deps.wins, "at", NOTEPAD))
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    t.join(5)
    assert r == "stale_target: window changed; observe again"
    assert deps.inputs.calls == []


async def test_toctou_foreground_changed_during_approval(app, deps):
    deps.wins.fg = UNKNOWN
    t = _approve_in_thread(deps, before=lambda: setattr(deps.wins, "fg", NOTEPAD))
    r = await call(app, "type", {"text": "hello", "why": "x"})
    t.join(5)
    assert r.startswith("stale_target: window changed")
    assert deps.inputs.calls == []


async def test_toctou_element_moved_during_approval(app, deps, monkeypatch):
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})
    t = _approve_in_thread(
        deps, before=lambda: monkeypatch.setattr(targets_mod, "current_rect", lambda h: (50, 0, 850, 600)))
    r = await call(app, "click", {"target": 2, "why": "x"})
    t.join(5)
    assert r.startswith("stale_target")
    assert deps.inputs.calls == []


async def test_toctou_drag_end_window_changed(app, deps):
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})
    t = _approve_in_thread(deps, before=lambda: setattr(deps.wins, "at", NOTEPAD))
    r = await call(app, "drag", {"start": {"x": 1, "y": 1}, "end": {"x": 9, "y": 9}, "why": "x"})
    t.join(5)
    assert r.startswith("stale_target")
    assert deps.inputs.calls == []


async def test_untargeted_type_checks_focused_password(app, deps):
    deps.focused_pwd = True
    assert (await call(app, "type", {"text": "pw", "why": "x"})) .startswith("blocked: password field")
    deps.focused_pwd = None
    assert (await call(app, "type", {"text": "pw", "why": "x"})).startswith("blocked: password check failed")
    assert deps.inputs.calls == []
    deps.focused_pwd = False
    assert (await call(app, "type", {"text": "ok", "why": "x"})).startswith("ok")


async def test_point_target_type_checks_point_password(app, deps):
    await call(app, "observe", {})
    deps.point_pwd = True
    r = await call(app, "type", {"text": "pw", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("blocked: password field")
    assert ("point", 60, 20) in deps.pwd_checks
    deps.point_pwd = None
    r = await call(app, "type", {"text": "pw", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("blocked: password check failed")
    assert deps.inputs.calls == []


async def test_paste_keys_check_focused_password(app, deps):
    deps.focused_pwd = True
    assert (await call(app, "key", {"keys": "ctrl+v", "why": "x"})).startswith("blocked: password field")
    assert (await call(app, "key", {"keys": "shift+insert", "why": "x"})).startswith("blocked: password field")
    assert (await call(app, "key", {"keys": "a", "why": "x"})).startswith("blocked: password field")
    deps.focused_pwd = None
    assert (await call(app, "key", {"keys": "a", "why": "x"})).startswith("blocked: password check failed")
    assert deps.inputs.calls == []
    deps.focused_pwd = False
    deps.pwd_checks.clear()
    assert (await call(app, "key", {"keys": "ctrl+s", "why": "x"})).startswith("ok")
    assert deps.pwd_checks == ["focused"]


async def test_targeted_type_rechecks_focused_password_after_click(app, deps):
    await call(app, "observe", {})
    orig_click = deps.inputs.click

    def click_focuses_pwd(x, y, button, count):
        orig_click(x, y, button, count)
        deps.focused_pwd = True

    deps.inputs.click = click_focuses_pwd
    r = await call(app, "type", {"text": "secret", "target": {"x": 60, "y": 20}, "why": "x"})
    assert r.startswith("blocked: password field")
    assert [c[0] for c in deps.inputs.calls] == ["click"]  # type_text was NOT called

    deps.inputs.calls.clear()
    deps.inputs.click = lambda x, y, b, c: (orig_click(x, y, b, c), setattr(deps, "focused_pwd", None))
    r2 = await call(app, "type", {"text": "secret", "target": 2, "why": "x"})
    assert r2.startswith("blocked: password check failed")
    assert [c[0] for c in deps.inputs.calls] == ["click"]


async def test_right_click_blocked_in_click_only(app, deps):
    deps.wins.at = TERMINAL
    await call(app, "observe", {})
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x", "button": "right"})
    assert r.startswith("blocked: click_only")
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x", "button": "middle"})
    assert r.startswith("blocked: click_only")
    assert deps.inputs.calls == []
    assert (await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x", "count": 2})).startswith("ok")


async def test_launch_only_app_names(app, deps):
    for bad in ("\\\\server\\share\\tool.exe", "C:\\x\\notepad.exe", "https://example.com/x.exe",
                "..\\notepad.exe", "notepad.exe:stream", "shell:startup"):
        r = await call(app, "launch", {"app": bad, "why": "x"})
        assert r == "blocked: launch accepts app names only", (bad, r)
    assert deps.wins.launched == []
    assert (await call(app, "launch", {"app": "notepad", "why": "x"})).startswith("ok")  # -> notepad.exe tier
    deps.cfg.allowed_apps.add("microsoft.windowsnotepad_8wekyb3d8bbwe!app")
    r = await call(app, "launch", {"app": "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App",
                                   "why": "x"})
    assert r.startswith("ok"), r
    assert deps.wins.launched == ["notepad.exe", "shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"]


async def test_stop_control_rechecked_after_approval(app, deps, bus_q):
    deps.wins.at = UNKNOWN
    await call(app, "observe", {})

    def approve_and_drop_hooks():
        while True:
            ev = bus_q.get(timeout=2)
            if ev.kind == "approval_request":
                deps.stop_ok = False
                deps.broker.answer(ev.data["request_id"], "once")
                return

    import threading
    t = threading.Thread(target=approve_and_drop_hooks, daemon=True)
    t.start()
    r = await call(app, "click", {"target": {"x": 5, "y": 5}, "why": "x"})
    t.join(timeout=2)
    assert r.startswith("blocked: no stop control")
    assert deps.inputs.calls == []


async def test_test_image_env_gated(deps, monkeypatch, capsys):
    monkeypatch.delenv("OPENAGI_TEST_TOOLS", raising=False)
    app_no = build_app(deps)
    tools_no = {t.name for t in await app_no.list_tools()}
    assert "test_image" not in tools_no

    monkeypatch.setenv("OPENAGI_TEST_TOOLS", "1")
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
