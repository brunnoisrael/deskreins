"""Release metadata stays consistent (PyPI package, MCP Registry entry, README)."""
import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_versions_and_names_match():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    pkg = server["packages"][0]
    assert server["version"] == pkg["version"] == project["version"]
    assert pkg["identifier"] == project["name"] == "deskreins"
    assert len(server["description"]) <= 100  # MCP Registry limit


def test_readme_proves_pypi_ownership_for_the_registry():
    server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"mcp-name: {server['name']} " in readme or f"mcp-name: {server['name']}\n" in readme
