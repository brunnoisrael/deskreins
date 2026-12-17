# ruff: noqa: F811
import json
import tomllib

import pytest
from tests.test_server import app, deps  # noqa: F401

from deskreins.cli import main
from deskreins.install import (
    install_claude_code,
    install_codex,
    install_gemini,
    install_opencode,
    json5_load,
    uninstall_claude_code,
    uninstall_codex,
    uninstall_gemini,
    uninstall_opencode,
)


def test_opencode_install_merges_and_uninstalls(tmp_path):
    (tmp_path / "opencode.jsonc").write_text(
        '// header comment\n{"mcp": {"servers": {"other": {"type": "local", "command": ["x"]}}}}'
    )
    install_opencode(tmp_path, "project")
    assert (tmp_path / "opencode.jsonc.bak").exists()
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "other" in cfg["mcp"]["servers"]
    assert cfg["mcp"]["servers"]["deskreins"]["command"][0].endswith("python.exe")
    assert cfg["mcp"]["servers"]["deskreins"]["timeout"] == 120_000  # not the 5 s default
    assert {"action": "deskreins_*", "resource": "*", "effect": "deny"} in cfg["permissions"]
    agent_txt = (tmp_path / ".opencode/agents/desktop.md").read_text()
    assert agent_txt.count("deskreins_*") == 1
    assert "Every action needs `why`" in agent_txt and "browsers" in agent_txt
    assert (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()

    uninstall_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "deskreins" not in cfg["mcp"]["servers"] and "other" in cfg["mcp"]["servers"]
    assert {"action": "deskreins_*", "resource": "*", "effect": "deny"} not in cfg.get("permissions", [])
    assert not (tmp_path / ".opencode/agents/desktop.md").exists()
    assert not (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()


def test_install_is_idempotent(tmp_path):
    install_opencode(tmp_path, "project")
    install_opencode(tmp_path, "project")
    assert json5_load((tmp_path / "opencode.jsonc").read_text())["permissions"].count(
        {"action": "deskreins_*", "resource": "*", "effect": "deny"}
    ) == 1


def test_json5_load_preserves_urls_inside_strings():
    data = json5_load('{\n  // comment\n  "url": "https://example.com/a/*b*/"\n}\n')
    assert data == {"url": "https://example.com/a/*b*/"}


def test_claude_code_server_lives_only_in_the_desktop_agent(tmp_path):
    install_claude_code(tmp_path, "project")
    agent = (tmp_path / ".claude/agents/desktop.md").read_text(encoding="utf-8")
    assert agent.startswith("---\nname: desktop\ndescription: \"Use proactively")
    assert "mcpServers:\n  - deskreins:\n      type: stdio\n" in agent
    assert "## Finishing work" in agent
    # The main agent must not get the server (a deny rule would also block the subagent).
    assert not (tmp_path / ".mcp.json").exists()
    assert not (tmp_path / ".claude/settings.json").exists()
    assert (tmp_path / ".claude/rules/deskreins.md").exists()
    skill = (tmp_path / ".claude/skills/desktop-control/SKILL.md").read_text(encoding="utf-8")
    assert "Agent tool with subagent_type `desktop`" in skill and "{{" not in skill
    removed = uninstall_claude_code(tmp_path, "project")
    assert len(removed) == 3 and not (tmp_path / ".claude/agents/desktop.md").exists()


def test_claude_code_install_removes_the_old_deny_setup(tmp_path):
    (tmp_path / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "deskreins": {"command": "x"}, "other": {"command": "y"}}}))
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text(json.dumps({"permissions": {
        "deny": ["mcp__deskreins__*"]}}))
    install_claude_code(tmp_path, "project")
    assert json5_load((tmp_path / ".mcp.json").read_text()) == {
        "mcpServers": {"other": {"command": "y"}}}
    assert not (tmp_path / ".claude/settings.json").exists()  # only our rule was in it


def test_codex_tools_skill_and_agents_block(tmp_path):
    agents = tmp_path / "AGENTS.md"
    agents.write_text("# My project rules\n\nUse tabs.\n", encoding="utf-8")
    install_codex(tmp_path, "project")
    install_codex(tmp_path, "project")  # idempotent
    cfg = tomllib.loads((tmp_path / ".codex/config.toml").read_text(encoding="utf-8"))
    assert cfg["mcp_servers"]["deskreins"]["args"][-1] == "deskreins"
    # Codex cuts tool calls at 60 s by default; batches and overlay confirmations need more.
    assert cfg["mcp_servers"]["deskreins"]["tool_timeout_sec"] >= 180
    text = agents.read_text(encoding="utf-8")
    assert text.startswith("# My project rules") and text.count("deskreins:begin") == 1
    skill = (tmp_path / ".agents/skills/desktop-control/SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: desktop-control\n")
    assert "## How to work" in skill and "Calling the tools" not in skill
    uninstall_codex(tmp_path, "project")
    assert agents.read_text(encoding="utf-8") == "# My project rules\n\nUse tabs.\n"
    assert "mcp_servers" not in tomllib.loads((tmp_path / ".codex/config.toml").read_text())
    assert not (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()


def test_codex_agents_file_we_created_is_removed(tmp_path):
    install_codex(tmp_path, "project")
    uninstall_codex(tmp_path, "project")
    assert not (tmp_path / "AGENTS.md").exists()


def test_server_command_is_portable(monkeypatch):
    from deskreins.install import common
    monkeypatch.setattr(common.sys, "prefix", r"C:\Users\x\AppData\Local\uv\cache\archive-v0\abc")
    assert common.server_command() == ["uvx", "deskreins"]
    monkeypatch.setattr(common.sys, "prefix", r"C:\Users\x\AppData\Roaming\uv\tools\deskreins")
    cmd = common.server_command()
    assert cmd[1:] == ["-m", "deskreins"] and cmd[0].lower().endswith("python.exe")


def test_config_prints_a_standard_mcp_entry(capsys):
    assert main(["config"]) == 0
    entry = json.loads(capsys.readouterr().out)["mcpServers"]["deskreins"]
    assert entry["args"][-1] == "deskreins"


def test_cli_install_uninstall_purge(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "appdata" / "deskreins"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "config.toml").write_text("max_image_edge = 1568\n")
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))

    proj = tmp_path / "proj"
    proj.mkdir()
    assert main(["install", "--client", "opencode", "--scope", "project", "--dir", str(proj)]) == 0
    assert (proj / "opencode.jsonc").exists()
    assert main(["uninstall", "--client", "opencode", "--scope", "project", "--dir", str(proj), "--purge"]) == 0
    assert not cfg_dir.exists()


def test_install_keeps_a_backup_of_every_version(tmp_path, capsys):
    cfg = tmp_path / "opencode.jsonc"
    cfg.write_text('// mine\n{"a": 1}\n')
    install_opencode(tmp_path, "project")
    assert "comments" in capsys.readouterr().out  # warned that comments were dropped
    cfg.write_text('// edited later\n{"a": 2}\n')
    install_opencode(tmp_path, "project")
    baks = sorted(p.read_text() for p in tmp_path.glob("opencode.jsonc.bak*"))
    assert any("edited later" in b for b in baks) and any("// mine" in b for b in baks)


def test_user_written_agent_is_backed_up_and_not_deleted(tmp_path):
    agent = tmp_path / ".opencode/agents/desktop.md"
    agent.parent.mkdir(parents=True)
    agent.write_text("my own desktop agent\n")
    install_opencode(tmp_path, "project")
    assert any("my own desktop agent" in p.read_text()
               for p in agent.parent.glob("desktop.md.bak*"))
    # A file the user rewrote after install is not ours anymore: uninstall keeps it.
    agent.write_text("rewritten by the user\n")
    removed = uninstall_opencode(tmp_path, "project")
    assert agent.exists() and agent not in removed
    assert not (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()


def test_uninstall_removes_empty_containers(tmp_path):
    install_opencode(tmp_path, "project")
    uninstall_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "mcp" not in cfg and "permissions" not in cfg


def test_bad_config_gives_clear_error(tmp_path, capsys):
    (tmp_path / "opencode.jsonc").write_text('{"a": 1,}')
    rc = main(["install", "--client", "opencode", "--scope", "project", "--dir", str(tmp_path)])
    assert rc == 1 and "opencode.jsonc" in capsys.readouterr().err
    (tmp_path / "opencode.jsonc").write_text('{"permissions": {"x": 1}}')
    rc = main(["install", "--client", "opencode", "--scope", "project", "--dir", str(tmp_path)])
    assert rc == 1 and "permissions" in capsys.readouterr().err


def test_opencode_always_on_instructions(tmp_path):
    install_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert cfg["instructions"] == [".opencode/deskreins.md"]
    txt = (tmp_path / ".opencode/deskreins.md").read_text(encoding="utf-8")
    assert "winget install" in txt and "desktop" in txt and "not permanent" in txt
    install_opencode(tmp_path, "project")  # idempotent
    assert json5_load((tmp_path / "opencode.jsonc").read_text())["instructions"] == [
        ".opencode/deskreins.md"]
    uninstall_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "instructions" not in cfg
    assert not (tmp_path / ".opencode/deskreins.md").exists()


def test_gemini_settings_and_context_block(tmp_path):
    settings = tmp_path / ".gemini" / "settings.json"
    settings.parent.mkdir()
    settings.write_text('{"theme": "Dracula", "mcpServers": {"other": {"command": "x"}}}')
    (tmp_path / "GEMINI.md").write_text("# Team notes\n", encoding="utf-8")
    install_gemini(tmp_path, "project")
    install_gemini(tmp_path, "project")  # idempotent
    cfg = json.loads(settings.read_text(encoding="utf-8"))
    entry = cfg["mcpServers"]["deskreins"]
    assert entry["args"][-1] == "deskreins" and "trust" not in entry and entry["timeout"] >= 60000
    assert cfg["mcpServers"]["other"] == {"command": "x"} and cfg["theme"] == "Dracula"
    ctx = (tmp_path / "GEMINI.md").read_text(encoding="utf-8")
    assert ctx.startswith("# Team notes") and ctx.count("deskreins:begin") == 1
    assert "## How to work" in ctx and "desktop-control` skill" not in ctx
    uninstall_gemini(tmp_path, "project")
    assert (tmp_path / "GEMINI.md").read_text(encoding="utf-8") == "# Team notes\n"
    assert json.loads(settings.read_text()) == {"theme": "Dracula",
                                                "mcpServers": {"other": {"command": "x"}}}


def test_gemini_files_we_created_are_removed(tmp_path):
    install_gemini(tmp_path, "project")
    uninstall_gemini(tmp_path, "project")
    assert not (tmp_path / "GEMINI.md").exists()
    assert not (tmp_path / ".gemini" / "settings.json").exists()


def test_log_command_tail_and_verify(tmp_path, monkeypatch, capsys):
    from deskreins.actionlog import ActionLog
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert main(["log"]) == 0 and "no action log yet" in capsys.readouterr().out
    log = ActionLog(tmp_path / "deskreins" / "actions.jsonl")
    log.write("click", "open the menu", {"target": 3}, "ok: clicked\nafter: changed (x)", False)
    assert main(["log", "--tail", "5"]) == 0
    out = capsys.readouterr().out
    assert "click" in out and "changed" in out and "open the menu" in out
    assert main(["log", "--verify"]) == 0 and "ok: 1 chained entries" in capsys.readouterr().out


def test_claude_code_plugin_files_match_the_templates():
    """plugins/claude-code and the marketplace are generated: run scripts/build_plugins.py."""
    from pathlib import Path

    from deskreins.install.claude_code import plugin_files

    root = Path(__file__).resolve().parent.parent
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    for rel, text in plugin_files(version).items():
        assert (root / rel).read_text(encoding="utf-8") == text, (
            f"{rel} is stale: run `uv run python scripts/build_plugins.py`")
    agent = (root / "plugins/claude-code/agents/desktop.md").read_text(encoding="utf-8")
    assert 'command: "uvx"' in agent and 'args: ["deskreins"]' in agent


@pytest.mark.anyio
async def test_mcpb_bundle_is_in_sync_and_links_are_well_formed(app):
    """mcpb/ is what scripts/build_mcpb.py writes; rerun it after changing tools or version."""
    import base64
    import tomllib
    from pathlib import Path
    from urllib.parse import parse_qs, unquote, urlsplit

    from deskreins.install import mcpb

    root = Path(__file__).resolve().parent.parent
    version = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    files = mcpb.bundle_files(version, mcpb.tool_summaries(await app.list_tools()))
    for rel, text in files.items():
        assert (root / rel).read_text(encoding="utf-8") == text, f"{rel} is stale: run build_mcpb.py"
    assert (root / mcpb.BUNDLE_DIR / "icon.png").exists()
    links = mcpb.install_links()
    assert json.loads(unquote(links["vscode"].split("?", 1)[1])) == {
        "name": "deskreins", "command": "uvx", "args": ["deskreins"]}
    assert unquote(links["vscode_web"].split("url=", 1)[1]) == links["vscode"]
    cfg = parse_qs(urlsplit(links["cursor"]).query)["config"][0]
    assert json.loads(base64.b64decode(cfg)) == {"command": "uvx", "args": ["deskreins"]}
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert links["vscode_web"] in readme and links["cursor"] in readme
