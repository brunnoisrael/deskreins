import json

from deskreins.actionlog import ActionLog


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


def test_chain_verifies_and_detects_tampering(tmp_path):
    from deskreins.actionlog import verify
    p = tmp_path / "a.jsonl"
    p.write_text('{"ts": 1, "tool": "old"}\n', encoding="utf-8")  # written before the chain
    log = ActionLog(p)
    log.write("click", "open", {"target": 3}, "ok: clicked\nafter: changed (settled in 0.2 s)", False)
    log.write("type", "fill", {"text": "secret"}, "ok: typed\nafter: no_change: NO visible", True)
    ActionLog(p).write("key", "save", {"keys": "ctrl+s"}, "stale_target: observe", False)  # new run
    v = verify(p)
    assert v.ok and v.entries == 3 and v.legacy == 1
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
    assert [r.get("effect") for r in rows[1:]] == ["changed", "no_change", "stale_target"]
    assert rows[1]["session"] == rows[2]["session"] != rows[3]["session"]
    assert rows[3]["prev"] == rows[2]["hash"]  # a new server run continues the chain

    lines = p.read_text(encoding="utf-8").splitlines()
    lines[2] = lines[2].replace('"fill"', '"edited"')
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v = verify(p)
    assert not v.ok and v.broken_at == 3 and "hash" in v.reason
    del lines[2]
    lines[1] = json.dumps(rows[1], ensure_ascii=False)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert verify(p).broken_at == 3  # a removed entry breaks the link
