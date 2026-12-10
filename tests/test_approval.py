import threading

from openagi_desktop.config import Config
from openagi_desktop.events import EventBus
from openagi_desktop.safety.approval import ApprovalBroker
from openagi_desktop.safety.policy import AppPolicy, Tier


def test_approval_answer_and_timeout(tmp_path):
    bus = EventBus()
    pol = AppPolicy(Config(set(), set()), tmp_path / "c.toml")
    br = ApprovalBroker(bus, pol)
    q = bus.subscribe()
    res = []
    t = threading.Thread(target=lambda: res.append(br.request("paint.exe", timeout_s=2)))
    t.start()
    req = q.get(timeout=1)
    assert req.kind == "approval_request" and req.data["exe"] == "paint.exe"
    br.answer(req.data["request_id"], "once")
    t.join()
    assert res == ["once"] and pol.tier("paint.exe") is Tier.FULL
    assert br.request("other.exe", timeout_s=0.1) == "timeout"
    assert pol.tier("other.exe") is Tier.UNKNOWN


def test_deny_answer_and_unknown_id(tmp_path):
    bus = EventBus()
    pol = AppPolicy(Config(set(), set()), tmp_path / "c.toml")
    br = ApprovalBroker(bus, pol)
    q = bus.subscribe()
    res = []
    t = threading.Thread(target=lambda: res.append(br.request("x.exe", timeout_s=2)))
    t.start()
    rid = q.get(timeout=1).data["request_id"]
    br.answer("bogus", "always")
    br.answer(rid, "deny")
    t.join()
    assert res == ["deny"] and pol.tier("x.exe") is Tier.DENIED


def test_empty_exe_request_denied_without_publish(tmp_path):
    bus = EventBus()
    br = ApprovalBroker(bus, AppPolicy(Config(set(), set()), tmp_path / "c.toml"))
    q = bus.subscribe()
    assert br.request("", timeout_s=0.1) == "deny"
    assert q.empty()


def test_timeout_publishes_answer_so_overlay_clears(tmp_path):
    bus = EventBus()
    pol = AppPolicy(Config(set(), set()), tmp_path / "c.toml")
    br = ApprovalBroker(bus, pol)
    q = bus.subscribe()
    assert br.request("paint.exe", timeout_s=0.1) == "timeout"
    kinds = []
    while not q.empty():
        ev = q.get_nowait()
        kinds.append((ev.kind, ev.data.get("answer")))
    assert ("approval_answer", "timeout") in kinds
