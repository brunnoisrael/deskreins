"""End-to-end runs: opencode + a local Ollama model drive deskreins on the real desktop.

Each run gets a fresh temp project (deskreins installed for opencode), its own settings folder
(so its action log counts the tool calls), a fixture window or files, and one `opencode run
--agent desktop` with the task prompt. A deterministic checker decides success. One JSONL line
per run goes to --out; bench/e2e_charts.py draws the charts.

    uv run python -m bench.opencode_e2e --models qwen2.5:7b-instruct --reps 1 --label before \\
        --out bench/results/e2e.jsonl
    uv run python -m bench.opencode_e2e ... --src <worktree>/src   # measure another checkout

It drives the live desktop: windows open and close for minutes. Run it when the PC is free.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OPENCODE = Path(os.environ.get("APPDATA", "")) / "npm/node_modules/@opencode/cli/bin/opencode.exe"
FIXTURE = ROOT / "bench" / "fixture_app.py"
CTX_SUFFIX = "-16k"  # Modelfile variants with num_ctx 16384 (Ollama's default context truncates)


@dataclass
class Task:
    id: str
    prompt: str
    check: tuple  # ("contains", file, text) | ("exists", file)
    fixture: bool = True
    fixture_args: list[str] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)


FIX = 'the window titled "deskreins-bench Fixture"'
TASKS = [
    Task("fx-click", f"In {FIX}, click the Confirm button.",
         ("contains", "fixture_state.txt", "confirmed")),
    Task("fx-type-field", f"In {FIX}, type ada_lovelace into the Username field, then click Submit.",
         ("contains", "fixture_state.txt", "ada_lovelace")),
    Task("fx-menu", f"In {FIX}, use the menu File > Export CSV.", ("exists", "export.csv")),
    Task("fx-checkbox", f'In {FIX}, tick the "I agree" checkbox, then click "Save agreement".',
         ("contains", "agree.txt", "agree=1")),
    Task("fx-wait", f'In {FIX}, the Start button is disabled while it shows "Loading...". Wait '
         'until it is ready, then click Start.', ("exists", "started.txt"),
         fixture_args=["--start-delay", "6"]),
    Task("notepad-save", "Open {work_dir}\\note.txt in Notepad, replace all of its text with "
         "deskreins-e2e-ok, save it and close Notepad.",
         ("contains", "note.txt", "deskreins-e2e-ok"), fixture=False,
         files={"note.txt": "initial content\n"}),
]


class _Recorder:
    """Pass-through proxy to Ollama that records, per request, the tool names offered to the
    model and the token counts. Tells a deskreins failure from opencode asking the model before
    the MCP server finished connecting (`opencode run` does not wait for it)."""

    def __init__(self, upstream: str = "http://localhost:11434"):
        self.upstream, self.requests = upstream, []
        rec = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                try:
                    j = json.loads(body)
                    if j.get("tools"):
                        rec.requests.append([t["function"]["name"] for t in j["tools"]])
                except ValueError:
                    pass
                req = urllib.request.Request(rec.upstream + self.path, data=body,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=600) as r:
                    self.send_response(r.status)
                    for k, v in r.headers.items():
                        if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                            self.send_header(k, v)
                    self.send_header("Connection", "close")
                    self.end_headers()
                    while chunk := r.read1(65536):
                        self.wfile.write(chunk)
                        self.wfile.flush()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def first_had_deskreins(self) -> bool | None:
        if not self.requests:
            return None
        return any(n.startswith("deskreins_") for n in self.requests[0])


def _kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)


def _pids(name: str) -> set[int]:
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    pids = set()
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[1].isdigit():
            pids.add(int(parts[1]))
    return pids


def _cleanup_servers() -> None:
    """opencode's background service keeps MCP servers alive between runs: stop both."""
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "
          "'opencode(-cli)?(\\.exe)? +serve|-m deskreins' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)


def ensure_ctx_model(model: str) -> str:
    """Create `<model>-16k` with num_ctx 16384 once; return its name."""
    name = model + CTX_SUFFIX
    have = subprocess.run(["ollama", "list"], capture_output=True, text=True).stdout
    if name not in have:
        with tempfile.TemporaryDirectory() as d:
            mf = Path(d) / "Modelfile"
            mf.write_text(f"FROM {model}\nPARAMETER num_ctx 16384\n", encoding="utf-8")
            subprocess.run(["ollama", "create", name, "-f", str(mf)], check=True,
                           capture_output=True)
    return name


def setup_project(proj: Path, model: str, src: Path | None,
                  codemode: bool = False, core: bool = False,
                  base_url: str = "http://localhost:11434/v1") -> dict[str, str]:
    sys.path.insert(0, str(ROOT / "src"))
    from deskreins.install import install_opencode, json5_load

    install_opencode(proj, "project")
    cfg_path = proj / "opencode.jsonc"
    cfg = json5_load(cfg_path.read_text(encoding="utf-8"))
    server_env = {"DESKREINS_NO_HOOKS": "1", "DESKREINS_NO_RELEASE_STALE": "1",
                  "APPDATA": str(proj / "appdata"), "PYTHONIOENCODING": "utf-8"}
    if src is not None:
        server_env["PYTHONPATH"] = str(src)
    server = cfg["mcp"]["servers"]["deskreins"]
    server["command"] = [sys.executable, "-m", "deskreins", *(["--tools", "core"] if core else [])]
    server["environment"] = server_env
    # Code Mode makes the model write JavaScript that calls the tools; small local models
    # often print that code instead of running it. Off = direct tool calls, like Claude Code,
    # Codex and Cursor expose MCP tools.
    server["codemode"] = codemode
    # opencode's default is 5 s for connect and for each request: too short for a cold start
    # and for wait_for (up to 30 s).
    server["timeout"] = 120_000
    cfg["provider"] = {"ollama": {
        "npm": "@ai-sdk/openai-compatible", "name": "Ollama",
        "options": {"baseURL": base_url, "apiKey": "ollama"},
        "models": {model: {"name": model, "tool_call": True, "attachment": False}},
    }}
    # The run calls the desktop agent directly, so the global deny that hides deskreins from
    # the main agent goes; the agent must use deskreins, not shell or file tools.
    cfg["permissions"] = [r for r in cfg.get("permissions", [])
                          if r.get("action") != "deskreins_*"]
    cfg["permissions"].extend(
        {"action": a, "resource": "*", "effect": "deny"}
        for a in ("shell", "bash", "edit", "write", "patch", "read", "glob", "grep", "webfetch",
                  "websearch", "question", "subagent", "task", "skill"))
    # The temp dir sits under the user profile, so opencode also merges the user's own configs,
    # which may deny deskreins globally: allow it last.
    cfg["permissions"].append({"action": "deskreins_*", "resource": "*", "effect": "allow"})
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    env = os.environ.copy()
    env.update(PWD=str(proj), XDG_DATA_HOME=str(proj / "data"))
    return env


def _check(task: Task, work: Path) -> tuple[bool, str]:
    kind, name, *rest = task.check
    p = work / name
    if not p.is_file():
        return False, f"missing {name}"
    if kind == "exists":
        return True, "ok"
    text = p.read_text(encoding="utf-8", errors="replace")
    return (rest[0] in text), ("ok" if rest[0] in text else f"{name} has {text[:60]!r}")


def _log_stats(appdata: Path) -> dict:
    log = appdata / "deskreins" / "actions.jsonl"
    calls = errors = 0
    kinds: dict[str, int] = {}
    if log.is_file():
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict) or "tool" not in rec:
                continue
            calls += 1
            res = str(rec.get("result") or rec.get("outcome") or "")
            if res and not res.startswith("ok"):
                errors += 1
                k = res.split(":", 1)[0][:30]
                kinds[k] = kinds.get(k, 0) + 1
    return {"tool_calls": calls, "tool_errors": errors, "error_kinds": kinds}


def _final_text(stdout: str) -> str:
    """Last assistant text from `opencode run --format json` events."""
    text = ""
    for line in stdout.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        part = ev.get("part") if isinstance(ev, dict) else None
        if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
            text = part["text"]
    return text


_FAIL_WORDS = ("could not", "couldn't", "unable", "failed", "not able", "cannot", "can't",
               "did not", "didn't", "não consegui", "falhou")


def run_one(task: Task, model: str, rep: int, label: str, src: Path | None,
            timeout_s: int, codemode: bool = False, core: bool = False,
            attempts: int = 4) -> dict:
    """One run; a run whose first model request lacked the deskreins tools (opencode's connect
    race) is retried, up to `attempts` times, and says how many races it took."""
    for i in range(attempts):
        row = _run_once(task, model, rep, label, src, timeout_s, codemode, core)
        row["races"] = i
        if row.get("tools_offered") is not False:
            return row
        print(f"  (opencode asked the model before deskreins connected; retry {i + 1})",
              flush=True)
    return row


def _run_once(task: Task, model: str, rep: int, label: str, src: Path | None,
              timeout_s: int, codemode: bool, core: bool) -> dict:
    proj = Path(tempfile.mkdtemp(prefix=f"e2e-{task.id}-"))
    work = proj / "work"
    work.mkdir()
    for name, text in task.files.items():
        (work / name).write_text(text, encoding="utf-8")
    rec = _Recorder()
    env = setup_project(proj, model, src, codemode, core, base_url=rec.url)
    notepads_before = _pids("Notepad.exe")
    fixture = None
    if task.fixture:
        fixture = subprocess.Popen([sys.executable, str(FIXTURE), "--work-dir", str(work),
                                    *task.fixture_args])
        time.sleep(2.0)
    prompt = task.prompt.format(work_dir=str(work))
    start = time.monotonic()
    timeout = crash = False
    stdout = ""
    try:
        res = subprocess.run([str(OPENCODE), "run", "--standalone", "--agent", "desktop",
                              "-m", f"ollama/{model}", "--format", "json", prompt],
                             cwd=proj, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
        stdout = res.stdout
        crash = res.returncode != 0
    except subprocess.TimeoutExpired as e:
        timeout = True
        stdout = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
    wall = time.monotonic() - start
    if os.environ.get("E2E_KEEP_STDOUT"):
        keep = Path(os.environ["E2E_KEEP_STDOUT"])
        keep.mkdir(parents=True, exist_ok=True)
        (keep / f"{label}-{model}-{task.id}-{rep}.jsonl".replace(":", "_")).write_text(
            stdout, encoding="utf-8")
    time.sleep(1.0)
    ok, reason = _check(task, work)
    final = _final_text(stdout)
    claimed = bool(final) and not any(w in final.lower() for w in _FAIL_WORDS)
    early = work / "early_clicks.txt"
    row = {
        "label": label, "codemode": codemode, "core": core,
        "tools_offered": rec.first_had_deskreins() if not codemode else None,
        "model_turns": len(rec.requests),
        "deskreins_tools": len({n for r in rec.requests for n in r if n.startswith("deskreins_")}),
        "model": model, "task": task.id, "rep": rep, "success": ok,
        "reason": reason, "claimed_done": claimed, "false_done": claimed and not ok,
        "wall_s": round(wall, 1), "timeout": timeout, "crash": crash,
        "early_clicks": int(early.read_text().strip()) if early.is_file() else 0,
        "final": final[-300:], "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        **_log_stats(proj / "appdata"),
    }
    if fixture is not None:
        _kill_tree(fixture.pid)
    for pid in _pids("Notepad.exe") - notepads_before:
        _kill_tree(pid)
    _cleanup_servers()
    rec.server.shutdown()
    if os.environ.get("E2E_KEEP_STDOUT"):
        log = proj / "appdata" / "deskreins" / "actions.jsonl"
        if log.is_file():
            shutil.copy(log, Path(os.environ["E2E_KEEP_STDOUT"]) /
                        f"{label}-{model}-{task.id}-{rep}.actions.jsonl".replace(":", "_"))
    if not os.environ.get("E2E_KEEP_PROJECT"):
        shutil.rmtree(proj, ignore_errors=True)
    else:
        row["project"] = str(proj)
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--tasks", nargs="*", default=[t.id for t in TASKS])
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--label", required=True, help="e.g. before / after")
    ap.add_argument("--src", type=Path, default=None, help="deskreins src dir to measure")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--codemode", action="store_true", help="keep opencode's Code Mode on")
    ap.add_argument("--core", action="store_true", help="serve the small core tool set")
    a = ap.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tasks = [t for t in TASKS if t.id in a.tasks]
    _cleanup_servers()
    for model in a.models:
        m = ensure_ctx_model(model)
        for rep in range(a.reps):
            for task in tasks:
                row = run_one(task, m, rep, a.label, a.src, a.timeout, a.codemode, a.core)
                with a.out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                print(f"{a.label} {m} {task.id} rep{rep}: {'PASS' if row['success'] else 'FAIL'} "
                      f"{row['wall_s']}s calls={row['tool_calls']} err={row['tool_errors']} "
                      f"{row['reason']}", flush=True)


if __name__ == "__main__":
    main()
