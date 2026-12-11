from openagi_desktop.cli import main
from openagi_desktop.install import (
    install_claude_code,
    install_codex,
    install_opencode,
    json5_load,
    uninstall_claude_code,
    uninstall_codex,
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
    assert cfg["mcp"]["servers"]["openagi-desktop"]["command"][0].endswith("python.exe")
    assert {"action": "openagi-desktop_*", "resource": "*", "effect": "deny"} in cfg["permissions"]
    agent_txt = (tmp_path / ".opencode/agents/desktop.md").read_text()
    assert agent_txt.count("openagi-desktop_*") == 1
    assert "Every action needs `why`" in agent_txt and "browsers" in agent_txt
    assert (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()

    uninstall_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "openagi-desktop" not in cfg["mcp"]["servers"] and "other" in cfg["mcp"]["servers"]
    assert {"action": "openagi-desktop_*", "resource": "*", "effect": "deny"} not in cfg.get("permissions", [])
    assert not (tmp_path / ".opencode/agents/desktop.md").exists()
    assert not (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()


def test_install_is_idempotent(tmp_path):
    install_opencode(tmp_path, "project")
    install_opencode(tmp_path, "project")
    assert json5_load((tmp_path / "opencode.jsonc").read_text())["permissions"].count(
        {"action": "openagi-desktop_*", "resource": "*", "effect": "deny"}
    ) == 1


def test_json5_load_preserves_urls_inside_strings():
    data = json5_load('{\n  // comment\n  "url": "https://example.com/a/*b*/"\n}\n')
    assert data == {"url": "https://example.com/a/*b*/"}


def test_claude_code_and_codex_install_uninstall(tmp_path, capsys):
    install_claude_code(tmp_path, "project")
    out = capsys.readouterr().out
    assert "EXPERIMENTAL: not verified" in out
    assert "openagi-desktop" in json5_load((tmp_path / ".mcp.json").read_text())["mcpServers"]
    uninstall_claude_code(tmp_path, "project")
    assert "openagi-desktop" not in json5_load((tmp_path / ".mcp.json").read_text()).get("mcpServers", {})

    install_codex(tmp_path, "project")
    assert "EXPERIMENTAL: not verified" in capsys.readouterr().out
    assert (tmp_path / ".codex/config.toml").exists()
    uninstall_codex(tmp_path, "project")
    assert not (tmp_path / ".agents/skills/desktop-control/SKILL.md").exists()


def test_cli_install_uninstall_purge(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "appdata" / "openagi-desktop"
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


def test_claude_code_agent_reuses_desktop_prompt(tmp_path):
    install_claude_code(tmp_path, "project")
    txt = (tmp_path / ".claude/agents/desktop.md").read_text()
    assert txt.startswith("---\nname: desktop\ndescription: \"Use proactively")
    assert "## Finishing work" in txt and "mcp__openagi-desktop__click" in txt


def test_opencode_always_on_instructions(tmp_path):
    install_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert cfg["instructions"] == [".opencode/openagi-desktop.md"]
    txt = (tmp_path / ".opencode/openagi-desktop.md").read_text(encoding="utf-8")
    assert "winget install" in txt and "desktop" in txt and "not permanent" in txt
    install_opencode(tmp_path, "project")  # idempotent
    assert json5_load((tmp_path / "opencode.jsonc").read_text())["instructions"] == [
        ".opencode/openagi-desktop.md"]
    uninstall_opencode(tmp_path, "project")
    cfg = json5_load((tmp_path / "opencode.jsonc").read_text())
    assert "instructions" not in cfg
    assert not (tmp_path / ".opencode/openagi-desktop.md").exists()
