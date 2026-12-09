import json

from openagi_desktop.actionlog import ActionLog


def test_log_redacts(tmp_path):
    log = ActionLog(tmp_path / "a.jsonl")
    args = {"text": "hunter2"}
    log.write("type", "fill pw", args, "ok", sensitive=True)
    raw = (tmp_path / "a.jsonl").read_text(encoding="utf-8")
    assert "hunter2" not in raw
    assert json.loads(raw)["args"]["text"] == "<redacted>"
    assert args["text"] == "hunter2"  # caller's dict untouched


def test_log_keeps_nonsensitive_and_appends(tmp_path):
    p = tmp_path / "sub" / "a.jsonl"
    log = ActionLog(p)
    log.write("type", "w", {"text": "hello"}, "ok", sensitive=False)
    log.write("click", "w", {"x": 1}, "ok", sensitive=True)
    lines = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["args"]["text"] == "hello" and lines[0]["tool"] == "type"
    assert lines[1]["args"] == {"x": 1} and "ts" in lines[1]


def test_write_failure_never_raises(tmp_path):
    d = tmp_path / "isdir"
    d.mkdir()
    ActionLog(d).write("click", "w", {"x": 1}, "ok", sensitive=False)  # must not raise


def test_long_fields_capped(tmp_path):
    p = tmp_path / "a.jsonl"
    ActionLog(p).write("type", "w" * 900, {"text": "a" * 900}, "r" * 900, sensitive=False)
    e = json.loads(p.read_text(encoding="utf-8"))
    assert len(e["why"]) <= 501 and e["why"].endswith("…")
    assert len(e["args"]["text"]) <= 501 and len(e["result"]) <= 501


def test_sensitive_redacts_all_but_whitelist_and_result(tmp_path):
    p = tmp_path / "a.jsonl"
    ActionLog(p).write("set_value", "fill pw", {"value": "hunter2", "target": "[3]", "x": 4,
                                                 "nested": {"k": ["hunter2"]}},
                       "typed hunter2 ok", sensitive=True)
    raw = p.read_text(encoding="utf-8")
    assert "hunter2" not in raw
    e = json.loads(raw)
    assert e["args"]["target"] == "[3]" and e["args"]["x"] == 4 and e["why"] == "fill pw"
