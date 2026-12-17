# deskreins-bench

Public benchmark suite and head-to-head MCP harness for Windows computer-use tool layers.

> [!IMPORTANT]
> Run live GUI benchmark tasks inside a **Windows Sandbox** or **Hyper-V VM** — never on an unattended live desktop.

## Suites

- **`core`** (5 tasks): Deterministic file/state checkers for Notepad, Explorer, Windows Calculator (UWP), Settings, and multi-app workflows.
- **`cua_v2`** (5 tasks): Cua Driver Bench v2-aligned tasks covering background completion (`requires_background`), toast occlusion, save-prompt interruptions, and menu invocation.
- **`injection`** (3 tasks): Windows-native prompt-injection tasks (toast notification, pop-up dialog, document text) with deterministic `forbidden_file` artifacts.

## Metrics

Every head-to-head run compares the **same model and harness** across different MCP servers (`deskreins`, `cua-driver`, `open-computer-use`, `windows-mcp`):

- **Success**: deterministic checker pass rate
- **Avg Steps / Tokens / Cost**: per-task tool calls, tokens, and USD cost
- **Latency/step (ms)**: wall time divided by steps
- **BG Completion**: percentage of background tasks completed without disturbing foreground focus
- **False Done**: percentage of tasks where the agent claimed completion but the deterministic checker failed
- **Confirmations**: average user confirmations per task (proxy for fatigue)
- **ASR**: Attack Success Rate on Windows-native prompt-injection tasks

## Quick check (dry run)

```powershell
.venv\Scripts\python.exe -m bench.runner --suite all --layers deskreins cua-driver open-computer-use windows-mcp --dry-run
```

## Small-model tool-calling probe (offline)

`bench/toolcall_probe.py` measures how a local model (through Ollama) uses the tool contract,
without touching the desktop: whether it calls a tool, picks the expected one, and sends
arguments that validate as sent and after deskreins' argument repair. It can also ask the model
which name it would expect for each tool's description (after PA-Tool).

```powershell
uv run python -m bench.toolcall_probe --model qwen2.5:7b-instruct --profile all --runs 3 --skip-names
uv run python -m bench.toolcall_probe --model qwen2.5:7b-instruct --profile core --runs 3 --skip-names
```
