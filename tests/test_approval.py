import threading

from openagi_desktop.events import EventBus
from openagi_desktop.safety.approval import ApprovalBroker


def _ask_in_thread(br, prompt, timeout_s=2):
    res = []
    t = threading.Thread(target=lambda: res.append(br.ask(prompt, timeout_s=timeout_s)))
    t.start()
    return t, res


def test_ask_answer_and_timeout():
    bus = EventBus()
    br = ApprovalBroker(bus)
    q = bus.subscribe()
    t, res = _ask_in_thread(br, "Digitar no campo de senha?")
    req = q.get(timeout=1)
    assert req.kind == "approval_request" and req.data["prompt"] == "Digitar no campo de senha?"
    br.answer(req.data["request_id"], "once")
    t.join()
    assert res == ["once"]
    assert br.ask("outra?", timeout_s=0.1) == "timeout"


def test_deny_answer_and_unknown_id():
    bus = EventBus()
    br = ApprovalBroker(bus)
    q = bus.subscribe()
    t, res = _ask_in_thread(br, "x?")
    rid = q.get(timeout=1).data["request_id"]
    br.answer("bogus", "always")
    br.answer(rid, "nonsense")  # unknown answers count as deny
    t.join()
    assert res == ["deny"]


def test_empty_prompt_denied_without_publish():
    bus = EventBus()
    br = ApprovalBroker(bus)
    q = bus.subscribe()
    assert br.ask("", timeout_s=0.1) == "deny"
    assert q.empty()


def test_timeout_publishes_answer_so_overlay_clears():
    bus = EventBus()
    br = ApprovalBroker(bus)
    q = bus.subscribe()
    assert br.ask("x?", timeout_s=0.1) == "timeout"
    kinds = []
    while not q.empty():
        ev = q.get_nowait()
        kinds.append((ev.kind, ev.data.get("answer")))
    assert ("approval_answer", "timeout") in kinds
