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


async def test_launch_dynamic_os_app_discovery_fallback_and_policy(app, deps, monkeypatch):
    from deskreins import app_discovery

    # Test dynamic Registry + Start/AppsFolder resolution without hardcoded aliases
    monkeypatch.setattr(app_discovery.shutil, "which", lambda _c: None)
    monkeypatch.setattr(app_discovery, "_registry_app_paths",
                        lambda q: [("msedge.exe", "msedge.exe")] if q == "edge" else [])
    assert app_discovery.resolve_installed_app("edge") == ("msedge.exe", "msedge.exe")

    monkeypatch.setattr(app_discovery, "_registry_app_paths", lambda q: [])
    monkeypatch.setattr(app_discovery, "_START_APPS_CACHE", [
        ("Microsoft Edge", "MSEdge"),
        ("Calculator", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
    ])
    assert app_discovery.resolve_installed_app("calculator") == (
        "microsoft.windowscalculator_8wekyb3d8bbwe!app",
        "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App",
    )

    # End-to-end launch fallback on Errno 2
    launched = []

    def fake_launch(arg):
        launched.append(arg)
        if arg == "edge.exe":
            raise FileNotFoundError(2, "No such file", arg)
        return 4242

    deps.wins.launch = fake_launch
    deps.resolve_app = lambda _q: ("msedge.exe", "msedge.exe")
    r = await call(app, "launch", {"app": "edge", "why": "open browser"})
    assert r.startswith("ok: launched edge (pid 4242)"), r
    assert launched == ["edge.exe", "msedge.exe"]


async def test_untargeted_type_refuses_non_editable_focus(app, deps):
    deps.focused_info = lambda: ("Hyperlink", "Amazon Games", None, False)
    r = await call(app, "type", {"text": "PlayStation", "why": "search"})
    assert r.startswith("not_focused:"), r
    assert deps.inputs.calls == []
