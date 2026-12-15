# ruff: noqa: F811
from __future__ import annotations

import pytest
from tests.test_server import app, call, deps  # noqa: F401

pytestmark = pytest.mark.anyio


async def test_session_report_mcp_tool_and_annotation(app, deps):
    tools = {t.name: t for t in await app.list_tools()}
    assert "session_report" in tools
    assert tools["session_report"].annotations.readOnlyHint is True

    await call(app, "observe", {})
    await call(app, "click", {"target": 2, "why": "click Save"})
    rep = await call(app, "session_report", {})
    assert f"session={deps.log.session}" in rep
    assert "click Save" in rep


async def test_loop_guard_does_not_false_trigger_cusum_after_six_distinct_calls(app, deps):
    for i in range(8):
        r = await call(app, "key", {"keys": f"f{(i % 4) + 1}", "why": f"step {i}"})
        assert "no new UI states reached" not in r, r


def test_security_hardening_invariants():
    from deskreins.safety.injection import datamark
    from deskreins.server import is_consequential

    assert is_consequential("Confirm and submit the entire wire transfer to external account now")
    marked = datamark("Hello\u202eWorld\u200b Test")
    assert "\u202e" not in marked and "\u200b" not in marked
    assert "\u2423" in marked
