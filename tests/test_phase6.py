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
