import base64
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from openagi_desktop.install import install_opencode, json5_load

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_llm import start_mock_llm

OPENCODE_CLI = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "@opencodedesktop" / "resources" / "opencode-cli.exe"


def _setup_project(tmp_path: Path, port: int) -> dict[str, str]:
    install_opencode(tmp_path, "project")
    cfg_path = tmp_path / "opencode.jsonc"
    cfg = json5_load(cfg_path.read_text(encoding="utf-8"))
    cfg["mcp"]["servers"]["openagi-desktop"]["environment"] = {
        "OPENAGI_TEST_TOOLS": "1",
        "OPENAGI_NO_OVERLAY": "1",
        "OPENAGI_NO_HOOKS": "1",
        "OPENAGI_NO_RELEASE_STALE": "1",
    }
    cfg["provider"] = {
        "mock": {
            "npm": "@ai-sdk/openai-compatible",
            "name": "Mock",
            "options": {"baseURL": f"http://127.0.0.1:{port}/v1", "apiKey": "x"},
            "models": {
                "vis": {
                    "name": "Mock vision",
                    "attachment": True,
                    "tool_call": True,
                    "modalities": {"input": ["text", "image"], "output": ["text"]},
                }
            },
        }
    }
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    env = os.environ.copy()
    # opencode resolves the project directory from $PWD when it is set (Git Bash
    # exports it), ignoring the subprocess cwd; point it at the temp project.
    env["PWD"] = str(tmp_path)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["OPENAGI_TEST_TOOLS"] = "1"
    env["OPENAGI_NO_OVERLAY"] = "1"
    env["OPENAGI_NO_HOOKS"] = "1"
    env["OPENAGI_NO_RELEASE_STALE"] = "1"
    return env


@pytest.mark.gui
def test_opencode_gating_and_image_passthrough(tmp_path):
    if not OPENCODE_CLI.exists():
        pytest.skip(f"opencode-cli.exe not installed at {OPENCODE_CLI}")

    log_path = tmp_path / "mock_requests.jsonl"
    srv, port, _ = start_mock_llm(log_path)
    try:
        env = _setup_project(tmp_path, port)
        # Warm MCP server connection until openagi-desktop itself is connected
        import time
        for _ in range(10):
            p = subprocess.run(
                [str(OPENCODE_CLI), "mcp", "list"],
                cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=30,
            )
            if any("openagi-desktop" in ln and "connected" in ln.lower() for ln in p.stdout.splitlines()):
                break
            time.sleep(0.5)

        res = subprocess.run(
            [str(OPENCODE_CLI), "run", "-m", "mock/vis", "test image passthrough"],
            cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60,
        )
        assert res.returncode == 0, res.stderr + res.stdout
    finally:
        srv.shutdown()

    reqs = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(reqs) >= 3

    # (a) main-agent catalog has no openagi-desktop namespace
    main_sys = json.dumps(reqs[0].get("messages", [])[:1])
    assert "openagi-desktop" not in main_sys

    # (c) subagent catalog contains openagi-desktop
    sub_reqs = [r for r in reqs if "openagi-desktop" in json.dumps(r.get("messages", [])[:1])]
    assert sub_reqs, "expected subagent request with openagi-desktop"

    # (d) request after subagent test_image contains a user image_url decoding to 640x200
    decoded_sizes = []
    for r in sub_reqs:
        for m in r.get("messages", []):
            if m.get("role") == "user" and isinstance(m.get("content"), list):
                for part in m["content"]:
                    if isinstance(part, dict) and part.get("type") == "image_url":
                        url = part["image_url"]["url"]
                        b64 = url.split(",", 1)[1]
                        im = Image.open(io.BytesIO(base64.b64decode(b64)))
                        decoded_sizes.append(im.size)
    assert (640, 200) in decoded_sizes, (
        f"expected 640x200 image_url, got {decoded_sizes}; "
        f"sub_msgs={[m for r in sub_reqs for m in r.get('messages', []) if m.get('role') in ('tool', 'user')]}"
    )


@pytest.mark.gui
def test_opencode_main_agent_cannot_force_execute(tmp_path):
    if not OPENCODE_CLI.exists():
        pytest.skip(f"opencode-cli.exe not installed at {OPENCODE_CLI}")

    log_path = tmp_path / "mock_force.jsonl"
    srv, port, _ = start_mock_llm(log_path, direct_path=True, force_exec=True)
    try:
        env = _setup_project(tmp_path, port)
        res = subprocess.run(
            [str(OPENCODE_CLI), "run", "-m", "mock/vis", "force execute"],
            cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60,
        )
        assert res.returncode == 0, res.stderr + res.stdout
    finally:
        srv.shutdown()

    reqs = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    tool_msgs = [m for r in reqs for m in r.get("messages", []) if m.get("role") == "tool"]
    assert any("Unknown tool" in str(m.get("content")) or "openagi-desktop" in str(m.get("content"))
               for m in tool_msgs)
