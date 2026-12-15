# deskreins

**Let any AI agent use your Windows PC — while you keep the reins.**

[![CI](https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml/badge.svg)](https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/deskreins)](https://pypi.org/project/deskreins/)
[![Python](https://img.shields.io/pypi/pyversions/deskreins)](https://pypi.org/project/deskreins/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

deskreins is a [Model Context Protocol](https://modelcontextprotocol.io) server that gives coding agents —
Claude Code, Codex, opencode, Cursor, VS Code, Claude Desktop, or any MCP client — real mouse and keyboard
control of a Windows desktop. Every app works, browsers and terminals included. A calm on-screen overlay
shows what the agent is doing, one hotkey stops it, and password fields always ask you first.

![The overlay while an agent works in Excel: a glowing border, a ghost cursor and a status card](docs/images/overlay_acting.png)

<!-- mcp-name: io.github.brunnoisrael/deskreins -->

## Why deskreins

- **Sees like a person, targets like a program.** `observe` returns a screenshot with numbered boxes
  *and* the Windows UI Automation tree as text (`[12] Button "Save" @(640,410)`). Agents click by id or
  by name instead of guessing pixels, and `zoom` reads small print.
- **Honest feedback after every action.** Each result ends with an `after:` line: which window is in
  front now and whether the screen really changed. Stale ids, covered windows and focus changes are
  refused instead of silently clicking the wrong thing.
- **Reliable input.** Any Unicode text, multi-monitor and per-monitor DPI, any key chord including the
  Windows key. Long text is pasted atomically, and your clipboard is restored afterwards and kept out of
  Win+V history. Apps like the new Notepad scramble fast synthetic keystrokes; deskreins doesn't.
- **You keep the reins.**
  - The overlay (border, status card, ghost cursor) is excluded from screenshots, so it never blinks
    and never confuses the model.
  - <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Pause</kbd> stops everything at once and releases held keys.
  - Touching the mouse or keyboard mid-action pauses the agent until you are done.
  - Typing into a password field asks you first, and that text never touches the clipboard.
  - Two agents can't fight over the cursor: a cross-process input lease serializes them.
- **Built for agent harnesses, not just raw MCP.** `deskreins install` wires up a dedicated `desktop`
  subagent, a skill and an always-on note for opencode, Claude Code and Codex. Your main agent keeps a
  small context and delegates screen work instead of spraying clicks.

<p align="center">
  <img src="docs/images/card_approval.png" width="360" alt="Approval card: Allow, Always, Deny, Stop">
  <img src="docs/images/card_stopped.png" width="360" alt="Stopped card with a Resume button">
</p>

## Quick start

Requirements: Windows 10 or 11 and [uv](https://docs.astral.sh/uv/) (or Python 3.11+ with pipx/pip).

```powershell
uv tool install deskreins
```

Then connect your agent.

### Claude Code

```powershell
deskreins install --client claude-code            # this project (.claude/)
deskreins install --client claude-code --scope global   # every project (~/.claude/)
```

This writes a `desktop` subagent that declares the server inline, so only that subagent connects to it
and your main session stays clean. It also writes a `desktop-control` skill and a rule in
`.claude/rules/`. Accept the folder-trust prompt the first time you open the project.

### Codex CLI

```powershell
deskreins install --client codex
```

This registers the server in `.codex/config.toml`, adds the `desktop-control` skill under
`.agents/skills/`, and appends a short marked block to `AGENTS.md`. Codex subagents inherit their
parent's MCP servers, so here the main agent drives the screen itself, guided by the skill.

### opencode

```powershell
deskreins install --client opencode
```

This writes a `desktop` subagent that alone may use the tools (a deny rule applies to every other
agent), plus the skill and an `instructions` entry.

### Any other MCP client (Cursor, VS Code, Claude Desktop, Windsurf, Gemini CLI…)

Use the standard entry:

```json
{
  "mcpServers": {
    "deskreins": { "command": "uvx", "args": ["deskreins"] }
  }
}
```

`deskreins config` prints the same entry, pointing at your installed copy. Clients that support
[server instructions](https://modelcontextprotocol.io/specification/2025-06-18/schema#initializeresult)
receive the usage guide automatically.

To remove an integration, run `deskreins uninstall --client <name>` with the same `--scope`. It only
deletes files it wrote, keeps a backup of every config it changed, and leaves the rest of `AGENTS.md`
untouched.

## Tools

| Tool | What it does | Annotations |
|---|---|---|
| `observe` | Screenshot with numbered boxes, the front window's UI elements, and the list of open windows | read-only |
| `screenshot` | Plain screenshot of the desktop, a monitor or a region | read-only |
| `zoom` | Magnified view of a region, for small text | read-only |
| `click` | Click an element id, a name or a point: left, right, middle, double, triple | destructive |
| `type` | Type text into the focused control or a target, any Unicode | destructive |
| `key` | Press any key or chord (`ctrl+s`, `alt+f4`, `win+r`…) | destructive |
| `scroll` | Scroll at a target | — |
| `drag` | Drag between two targets | destructive |
| `focus_window` | Bring a window to the front by title, exe or handle | — |
| `launch` | Start an app (`notepad`, `msedge`, `shell:AppsFolder\…`) or open a URL, and wait for its window | destructive |
| `narrate` | Show the agent's plan in the overlay | read-only |
| `wait` | Let the UI settle (max 30 s) | read-only |

Every action takes a `why`, one short sentence shown to you in the overlay. Results are plain text
with stable codes: `ok`, `stale_target`, `busy`, `paused` and `bad_args` mean "adjust and retry";
`stopped`, `denied` and `blocked` mean "stop and tell the user".

## How it works

```mermaid
flowchart LR
    A[Main agent] -- delegates a goal --> S[desktop subagent]
    S -- MCP stdio --> D[deskreins]
    D --> P[Perception<br/>screen capture + UI Automation]
    D --> I[Input<br/>SendInput, clipboard paste]
    D --> G[Guards<br/>stale targets, password gate,<br/>stop hotkey, takeover, input lease]
    D --> O[Overlay<br/>PySide6, excluded from capture]
```

The loop each agent runs is **observe → act → read `after:` → observe**. Ids are bound to the
observation that produced them. If the window moved, closed or got covered, the action is refused
with `stale_target` rather than landing somewhere else.

## Safety model

deskreins gives an agent the same power you have at the keyboard, so it is designed around keeping
you informed and able to interrupt, not around pretending the agent is sandboxed.

- **Visible:** an animated border and a status card are on screen whenever an agent works. The card
  shows the current goal, the last steps and a Stop button.
- **Interruptible:** the stop hotkey works system-wide. Physical input pauses the agent mid-action.
- **Secrets:** typing into password fields needs your click on *Allow*. Typed text is redacted from the
  local action log (`%APPDATA%\deskreins\actions.jsonl`).
- **Denylist:** apps listed in `denied_apps` are never touched.
- **Prompt injection:** screen content is untrusted. The server instructions tell the model to treat
  on-screen text as data, but no tool can fully prevent a model from being misled by what it reads.
  Supervise agents on sites and documents you don't trust.
- **Windows limits:** the UAC secure desktop accepts no synthetic input (you click "Yes"). Windows
  running as administrator can't be controlled from a normal process (UIPI); deskreins reports this
  instead of failing silently.

## Configuration

Optional settings live in `%APPDATA%\deskreins\config.toml`:

```toml
stop_hotkey = "ctrl+alt+pause"
denied_apps = ["keepass.exe"]     # never touched
confirm_password_typing = true
language = "auto"                 # overlay text: auto (Windows display language), en, pt
bubble_corner = "bottom-right"
max_image_edge = 1568             # longest screenshot side sent to the model
```

## Development

```powershell
git clone https://github.com/brunnoisrael/deskreins
cd deskreins
uv sync
uv run pytest -m "not gui"   # fast suite, no windows opened
uv run pytest -m gui         # drives a real desktop: opens Notepad and overlay windows
uv run ruff check src tests
```

Releases are tag-driven: pushing `vX.Y.Z` publishes to PyPI (trusted publishing) and to the
official MCP Registry as `io.github.brunnoisrael/deskreins`.

## License

[MIT](LICENSE) © Brunno Israel
