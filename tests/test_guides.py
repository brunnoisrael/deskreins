# ruff: noqa: F811
"""Per-app guides (app_guide), launch fast paths and the core tool profile."""
from __future__ import annotations

import pytest
from tests.test_server import app, call, deps  # noqa: F401

from deskreins import guides
from deskreins.server import CORE_TOOLS, build_app

pytestmark = pytest.mark.anyio


def test_every_guide_is_well_formed():
    names = [g.name for g in guides.all_guides()]
    assert {"windows", "settings", "explorer", "browser", "notepad", "excel", "word",
            "powerpoint", "paint"} <= set(names)
    assert len(names) == len(set(names))
    for g in guides.all_guides():
        assert g.title and g.description and g.apps, g.name
        assert all(a.endswith(".exe") for a in g.apps), g.name
        assert "Fast paths" in g.sections and "Pitfalls" in g.sections, g.name
        assert len(g.body) < 4000, f"{g.name} guide is too long for a small context"
    # One exe maps to one guide (the shell guide is never announced in front of Explorer).
    assert guides.for_exe("explorer.exe").name == "explorer"
    assert guides.for_exe("EXCEL.EXE").name == "excel"
    assert guides.for_exe("unknown.exe") is None


def test_find_by_name_exe_or_title_and_topics():
    assert guides.find("excel").name == "excel"
    assert guides.find("winword.exe").name == "word"
    assert guides.find("msedge").name == "browser"
    text = guides.render("excel", "fast")
    assert text.startswith("# Microsoft Excel - Fast paths") and "ctrl+g" in text
    assert "topics: Fast paths" in guides.render("excel", "nonsense")
    assert guides.render("photoshop").startswith("no guide for 'photoshop'")
    assert guides.render(None).startswith("app guides")


async def test_app_guide_tool_and_observe_hint(app, deps):
    r = await call(app, "app_guide", {})
    assert r.startswith("ok: app guides") and "- excel:" in r
    r = await call(app, "app_guide", {"app": "notepad", "topic": "pitfalls"})
    assert r.startswith("ok: # Notepad - Pitfalls")
    tools = {t.name: t for t in await app.list_tools()}
    assert tools["app_guide"].annotations.readOnlyHint is True
    obs = await call(app, "observe", {})  # the fake front window is Notepad
    assert 'guide: app_guide("notepad")' in obs
    assert "app_guide(app)" in app.instructions


async def test_launch_opens_settings_pages_known_folders_and_folders(app, deps, tmp_path):
    for ok in ("ms-settings:bluetooth", "shell:Downloads", str(tmp_path)):
        r = await call(app, "launch", {"app": ok, "why": "x"})
        assert r.startswith("ok"), (ok, r)
    assert deps.wins.launched == ["ms-settings:bluetooth", "shell:Downloads", str(tmp_path)]
    afile = tmp_path / "x.exe"
    afile.write_text("")
    for bad in (str(afile), "shell:Startup", "shell:sendto", "ms-settings:x y",
                "\\\\server\\share"):
        r = await call(app, "launch", {"app": bad, "why": "x"})
        assert r.startswith("bad_args: launch takes"), (bad, r)


async def test_core_profile_offers_fewer_tools(deps, monkeypatch):
    monkeypatch.setenv("DESKREINS_TOOLS", "core")
    core = build_app(deps)
    names = {t.name for t in await core.list_tools()}
    assert names == set(CORE_TOOLS)
    assert "invoke_menu" not in core.instructions and "zoom" not in names
    r = await call(core, "batch", {"why": "x", "steps": [{"tool": "wait", "seconds": 0}]})
    assert r.startswith("ok: batch done"), r  # batch still runs every action tool


async def test_skill_and_guides_as_resources_and_a_prompt(app):
    uris = {str(r.uri) for r in await app.list_resources()}
    assert "skill://deskreins/desktop-control/SKILL.md" in uris
    assert "skill://deskreins/desktop-control/apps/excel.md" in uris
    skill = (await app.read_resource("skill://deskreins/desktop-control/SKILL.md"))[0].content
    assert skill.startswith("---\nname: desktop-control\n") and "(apps/excel.md)" in skill
    guide = (await app.read_resource("skill://deskreins/desktop-control/apps/excel.md"))[0].content
    assert guide.startswith("# Microsoft Excel") and "ctrl+g" in guide
    prompts = {p.name: p for p in await app.list_prompts()}
    msg = await app.get_prompt("desktop_task", {"goal": "save the note"})
    assert "desktop_task" in prompts and "save the note" in msg.messages[0].content.text
