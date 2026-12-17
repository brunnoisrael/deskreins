# ruff: noqa: F811
"""The thin CLI: a local daemon keeps observations between `deskreins call` commands."""
from __future__ import annotations

import threading
import time

import httpx
import pytest
from tests.test_server import app, deps  # noqa: F401

from deskreins import cli, daemon


def test_parse_args_takes_json_values_and_plain_strings():
    assert daemon.parse_args(["target=12", "why=open the menu", "expect={\"text\": \"Save\"}",
                              "count=2", "flag=true"]) == {
        "target": 12, "why": "open the menu", "expect": {"text": "Save"}, "count": 2, "flag": True}
    assert daemon.parse_args(['{"keys": "ctrl+s"}']) == {"keys": "ctrl+s"}
    with pytest.raises(ValueError):
        daemon.parse_args(["oops"])


@pytest.fixture
def running(app, tmp_path):
    path = tmp_path / "daemon.json"
    t = threading.Thread(target=daemon.serve, args=(app,), kwargs={"path": path, "idle_minutes": 0},
                         daemon=True)
    t.start()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not (daemon.read_state(path) and
                                                daemon._alive(daemon.read_state(path))):
        time.sleep(0.05)
    assert daemon.read_state(path), "daemon did not start"
    yield path
    daemon.stop(path)
    t.join(10)


def test_ids_survive_between_separate_calls(running, deps, tmp_path):
    text, err = daemon.call("observe", {}, path=running, image_dir=tmp_path, start=False)
    assert not err and "obs=1" in text
    assert "image: " in text  # the screenshot is saved as a file a shell agent can open
    # A second, separate client still sees the observation the first one made.
    text, err = daemon.call("click", {"target": 2, "why": "press save"}, path=running,
                            image_dir=tmp_path, start=False)
    assert not err and text.startswith("ok: left click"), text
    assert deps.inputs.calls, "the click reached the input layer"


def test_errors_set_the_flag_and_tools_are_listed(running, tmp_path):
    text, err = daemon.call("click", {"why": "x"}, path=running, image_dir=tmp_path, start=False)
    assert err and "target" in text
    names = {t.name for t in daemon.list_tools(path=running, start=False)}
    assert {"observe", "click", "batch"} <= names


def test_requests_without_the_token_are_refused(running):
    port = daemon.read_state(running)["port"]
    r = httpx.post(f"http://127.0.0.1:{port}/mcp", json={}, timeout=5)
    assert r.status_code == 401
    r = httpx.post(f"http://127.0.0.1:{port}/shutdown", timeout=5)
    assert r.status_code == 401
    assert daemon._alive(daemon.read_state(running))


def test_stop_removes_the_state_file(running):
    assert daemon.stop(running)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and running.exists():
        time.sleep(0.05)
    assert not running.exists()


def test_call_without_a_daemon_explains_how_to_start_one(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert cli.main(["call", "observe", "--no-start"]) == 1
    assert "deskreins daemon" in capsys.readouterr().out


def test_rebinding_hosts_and_browser_origins_are_refused(running):
    port = daemon.read_state(running)["port"]
    token = daemon.read_state(running)["token"]
    auth = {"Authorization": f"Bearer {token}"}
    url = f"http://127.0.0.1:{port}/mcp"
    # A web page that rebound its own name to 127.0.0.1 sends its own Host.
    r = httpx.post(url, json={}, headers={**auth, "Host": f"evil.example:{port}"}, timeout=5)
    assert r.status_code == 403
    r = httpx.post(url, json={}, headers={**auth, "Origin": "https://evil.example"}, timeout=5)
    assert r.status_code == 403
    # The real client (no Origin, our Host) still works.
    text, err = daemon.call("click", {"why": "x"}, path=running, start=False)
    assert err and "target" in text


def test_token_file_is_readable_only_by_the_user(running):
    import subprocess
    import sys
    if sys.platform != "win32":
        pytest.skip("Windows ACL")
    acl = subprocess.run(["icacls", str(running)], capture_output=True, text=True).stdout
    assert "(I)" not in acl  # nothing inherited from the parent folder
    assert "BUILTIN\\Users" not in acl and "Everyone" not in acl
