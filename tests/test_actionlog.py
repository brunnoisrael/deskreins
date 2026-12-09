import json

from openagi_desktop.actionlog import ActionLog


def test_log_redacts(tmp_path):
    log = ActionLog(tmp_path / "a.jsonl")
    args = {"text": "hunter2"}
    log.write("type", "fill pw", args, "ok", sensitive=True)
    raw = (tmp_path / "a.jsonl").read_text()
    assert "hunter2" not in raw
    assert json.loads(raw)["args"]["text"] == "<redacted>"
    assert args["text"] == "hunter2"  # caller's dict untouched


def test_log_keeps_nonsensitive_and_appends(tmp_path):
    p = tmp_path / "sub" / "a.jsonl"
    log = ActionLog(p)
    log.write("type", "w", {"text": "hello"}, "ok", sensitive=False)
    log.write("click", "w", {"x": 1}, "ok", sensitive=True)
    lines = [json.loads(l) for l in p.read_text().splitlines()]
    assert lines[0]["args"]["text"] == "hello" and lines[0]["tool"] == "type"
    assert lines[1]["args"] == {"x": 1} and "ts" in lines[1]
