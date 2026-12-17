<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.svg">
  <img alt="deskreins: let any AI agent use your Windows PC, while you keep the reins" src="docs/brand/banner-light.svg" width="720">
</picture>

<p>
  <a href="https://pypi.org/project/deskreins/"><img alt="PyPI" src="https://img.shields.io/pypi/v/deskreins?color=818CF8&label=pypi"></a>
  <a href="https://pypi.org/project/deskreins/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/deskreins?color=38BDF8"></a>
  <a href="https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.brunnoisrael/deskreins"><img alt="MCP Registry" src="https://img.shields.io/badge/MCP%20Registry-listed-C084FC"></a>
  <img alt="Windows 10 | 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-2DD4BF">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-64748B"></a>
</p>

<p>
  <b>Works with</b>&nbsp;
  <img alt="Claude Code" src="https://img.shields.io/badge/Claude%20Code-subagent-D97757?logo=anthropic&logoColor=white">
  <img alt="Codex" src="https://img.shields.io/badge/Codex%20CLI-skill-111827">
  <img alt="opencode" src="https://img.shields.io/badge/opencode-subagent-0EA5E9">
  <img alt="Gemini CLI" src="https://img.shields.io/badge/Gemini%20CLI-context-4285F4?logo=googlegemini&logoColor=white">
  <img alt="Cursor" src="https://img.shields.io/badge/Cursor-MCP-000000?logo=cursor&logoColor=white">
  <img alt="VS Code" src="https://img.shields.io/badge/VS%20Code-MCP-007ACC">
  <img alt="Claude Desktop" src="https://img.shields.io/badge/Claude%20Desktop-MCP-D97757?logo=anthropic&logoColor=white">
</p>

<p>
  <b>English</b> · <a href="README.pt-BR.md">Português (Brasil)</a>
</p>

<p>
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-connect-your-agent">Connect your agent</a> ·
  <a href="#-tools">Tools</a> ·
  <a href="#️-safety-model">Safety model</a> ·
  <a href="#-faq">FAQ</a> ·
  <a href="#️-roadmap">Roadmap</a>
</p>

</div>

---

**deskreins** is a [Model Context Protocol](https://modelcontextprotocol.io) server that gives AI agents real
mouse and keyboard control of a Windows desktop. Every app works, browsers, terminals and legacy Win32
included. A calm on-screen overlay shows what the agent is doing and why. One hotkey stops it, and
password fields always ask you first.

<div align="center">
  <img src="docs/images/overlay_acting.png" width="860" alt="The overlay over a spreadsheet: glowing border, ghost cursor and the status card with the goal and the last steps">
  <br><sub>The overlay as deskreins draws it: flowing border, ghost cursor, and a status card with the goal, the last steps and a Stop button.</sub>
</div>

<!-- mcp-name: io.github.brunnoisrael/deskreins -->

## ✨ Highlights

|  |  |
|---|---|
| 🎯 **Sees like a person, targets like a program** | `observe` returns a screenshot with numbered boxes *and* the Windows UI Automation tree as text (`[12] Button "Save" @(640,410)`). Agents click by id or by name instead of guessing pixels, and `zoom` reads small print. |
| 🔍 **Evidence after every action** | Each result ends with `after:`: `changed`, `no_change` or `unverified`, the window in front, the UI elements that appeared or went away, and whether typed text really landed in the field. Pass `expect` and the server checks the outcome for you. Stale ids, covered windows and coordinates whose screen changed are refused instead of clicking the wrong thing. |
| ⌨️ **Input that just works** | Any Unicode, multi-monitor and per-monitor DPI, any key chord including <kbd>Win</kbd>. Long text is pasted atomically, and your clipboard is restored and kept out of Win+V history. Apps like the new Notepad scramble fast synthetic keystrokes; deskreins doesn't. |
| 🫱 **You keep the reins** | A border, a status card and a ghost cursor show every step, and they're excluded from screenshots so they never blink or confuse the model. <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Pause</kbd> stops everything. Touching the mouse pauses the agent. Password fields ask first. |
| ⚡ **Fewer round-trips** | `wait_for` returns the moment a window or text appears, `batch` runs a predictable sequence (validated up front, stops at the first failure) and `set_value` fills a field in one call through UI Automation. |
| 🧩 **Made for agent harnesses** | `deskreins install` sets up a dedicated `desktop` subagent, a skill and an always-on note for Claude Code, Codex, opencode and Gemini CLI. Your main agent keeps a small context and delegates screen work. |
| 📐 **Standards first** | MCP tool annotations, server instructions, `isError` results, a PyPI package runnable with `uvx`, and a listing in the official MCP Registry. |

<div align="center">
  <img src="docs/images/card_approval.png" width="300" alt="Approval card with Allow, Always, Deny and Stop">
  &nbsp;
  <img src="docs/images/card_stopped.png" width="300" alt="Stopped card with a Resume button">
  &nbsp;
  <img src="docs/images/card_refused.png" width="300" alt="Card showing a refused action">
</div>

## 🚀 Quick start

> [!NOTE]
> Requires Windows 10 or 11. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first, or use Python 3.11+ with `pipx`.

```powershell
uv tool install deskreins
deskreins install --client claude-code     # or: codex, opencode, gemini
```

Open your agent and ask for something on screen, for example *"open Excel, export the Q3 report as PDF to
Documents"*. The overlay appears while it works.

## 🔌 Connect your agent

<details open>
<summary><b>Claude Code</b>: dedicated <code>desktop</code> subagent</summary>

```powershell
deskreins install --client claude-code                  # this project (.claude/)
deskreins install --client claude-code --scope global   # all projects (~/.claude/)
```

This writes `.claude/agents/desktop.md` with the server declared **inline**, so only that subagent
connects to it and your main session never carries the screen tools. It also adds a `desktop-control`
skill and an always-on rule in `.claude/rules/`. Accept the folder-trust prompt the first time.

Or install it as a plugin (the same subagent and skill; the server starts with `uvx`), from inside
Claude Code 2.1.275 or later:

```text
/plugin install deskreins --marketplace brunnoisrael/deskreins
```
</details>

<details>
<summary><b>Codex CLI</b>: tools plus a skill</summary>

```powershell
deskreins install --client codex
```

This registers the server in `.codex/config.toml`, adds the `desktop-control` skill under `.agents/skills/`,
and appends a short marked block to `AGENTS.md` without touching the rest of the file. Codex subagents
inherit their parent's MCP servers, so the main agent drives the screen itself, guided by the skill.
</details>

<details>
<summary><b>opencode</b>: dedicated <code>desktop</code> subagent</summary>

```powershell
deskreins install --client opencode
```

This writes a `desktop` subagent that is the only agent allowed to use the tools (a deny rule covers the
others), plus the skill and an entry in the config's `instructions`.
</details>

<details>
<summary><b>Gemini CLI</b>: tools plus a <code>GEMINI.md</code> guide</summary>

```powershell
deskreins install --client gemini                  # this project (.gemini/, GEMINI.md)
deskreins install --client gemini --scope global   # ~/.gemini/
```

This adds the server to `settings.json` without `trust`, so you still confirm each tool call, and
appends the operating guide to a marked block of `GEMINI.md` without touching the rest of the file.
</details>

<details>
<summary><b>Cursor · VS Code · Claude Desktop · Windsurf · any MCP client</b></summary>

One click, where the client supports it (the server starts with `uvx`, so install
[uv](https://docs.astral.sh/uv/) first):

- **VS Code**: [Install in VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522deskreins%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522deskreins%2522%255D%257D). You review the entry before it is added.
- **Cursor**: paste this link in your browser's address bar:
  `cursor://anysphere.cursor-deeplink/mcp/install?name=deskreins&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJkZXNrcmVpbnMiXX0%3D`
- **Claude Desktop**: download `deskreins-<version>.mcpb` from the
  [latest release](https://github.com/brunnoisrael/deskreins/releases/latest) and open it. Claude
  Desktop manages Python itself; the extension settings offer text-only mode and the core tool set.

Or add this entry by hand:

```json
{
  "mcpServers": {
    "deskreins": { "command": "uvx", "args": ["deskreins"] }
  }
}
```

`deskreins config` prints this entry pointing at your installed copy. In VS Code, the top-level key is
`servers` instead of `mcpServers`.
</details>

To remove an integration, run `deskreins uninstall --client <name>` with the same `--scope`. It only
deletes files it wrote, backs up every config it changes, and leaves the rest of your `AGENTS.md` or
`GEMINI.md` alone.

<details>
<summary><b>No MCP? Drive it from a shell</b></summary>

An agent that can only run commands can use the same tools through `deskreins call`. The first call
starts a local daemon that keeps the last observation, so ids from one command work in the next:

```powershell
deskreins call observe
deskreins call click target=12 why="open the File menu"
deskreins call type text="hello" target="Search" why="search for it"
deskreins tools            # every tool and its parameters
deskreins daemon --stop    # it also exits by itself after 30 idle minutes
```

Values are read as JSON when they can be (`target=12`, `expect='{"text":"Saved"}'`), otherwise as text.
Screenshots are saved as image files and their path is printed. The exit code is 1 when the tool
returned an error. The daemon listens only on 127.0.0.1 and needs a token that is stored in your
settings folder.
</details>

## 🧰 Tools

| Tool | What it does | Hints |
|---|---|:---:|
| `observe` | Screenshot with numbered boxes, the front window's UI elements (with OCR fallback) and open windows; supports `delta=True` | 👁️ read-only |
| `screenshot` | Plain screenshot of the desktop, a monitor or a region | 👁️ read-only |
| `zoom` | Magnified view of a region, for small text | 👁️ read-only |
| `click` | Click an element id, a name or a point (supports `background=True` via UIA / PostMessage) | ✍️ destructive |
| `type` | Type text into the focused control or a target, any Unicode | ✍️ destructive |
| `set_value` | Replace a field's value through UI Automation and read it back | ✍️ destructive |
| `invoke_menu` | Invoke a menu item by path (e.g. `File > Save`) without opening menus visually | ✍️ destructive |
| `key` | Press any key or chord: `ctrl+s`, `alt+f4`, `win+r` | ✍️ destructive |
| `scroll` | Scroll at a target | ↕️ |
| `drag` | Drag between two targets | ✍️ destructive |
| `focus_window` | Bring a window to the front by title, exe or handle | ↕️ |
| `launch` | Start an app (`notepad`, `msedge`, `shell:AppsFolder\…`), open a URL, a Settings page (`ms-settings:bluetooth`) or a folder, then wait for its window | ✍️ destructive |
| `wait_for` | Return as soon as a window or text appears, or disappears (max 30 s) | 👁️ read-only |
| `batch` | Run up to 20 actions in order, validated first, stopping at the first failure | ✍️ destructive |
| `narrate` | Show the agent's plan in the overlay | 👁️ read-only |
| `session_report` | Behavioral narrative of the current session from the hash-chained log | 👁️ read-only |
| `wait` | Fixed pause, for when there is nothing specific to wait for | 👁️ read-only |
| `app_guide` | Fast paths, shortcuts and pitfalls for common apps (Excel, Word, PowerPoint, browsers, Explorer, Settings, Notepad, Paint); `observe` names the guide of the app in front | 👁️ read-only |

Small models do better with fewer tools: `deskreins install --client <name> --tools core` offers 11 of them (`batch` still runs every action).

Every action takes a `why`, one short sentence shown to you in the overlay, and an optional `expect`
(a text or window that should appear) that the server waits for and checks. Results are plain text with
stable codes. `ok` means success. `stale_target`, `unexpected`, `busy`, `paused` and `bad_args` mean
"adjust and retry". `stopped`, `denied` and `blocked` mean "stop and tell the user". Refusals are returned with
`isError: true`.

## ⚙️ How it works

```mermaid
flowchart LR
    U([You]) -. stop hotkey / takeover / approvals .-> D
    A[Main agent] -- goal + done criteria --> S[desktop subagent]
    S -- MCP stdio --> D[deskreins]
    D --> P[Perception<br/>screen capture + UI Automation]
    D --> I[Input<br/>SendInput · atomic paste]
    D --> G[Guards<br/>stale targets · password gate<br/>loop guard · input lease]
    D --> O[Overlay<br/>PySide6 · excluded from capture]
```

The agent loop is **observe → act → read `after:` → observe**. Ids are bound to the observation that
produced them. If the window moved, closed or got covered, the action is refused with `stale_target`
rather than landing somewhere else. The design follows published guidance and results on computer-use
agents: hybrid UIA + set-of-marks perception (UFO2), post-action verification and loop guards against
the most common failure modes (MAST), and consequence-based confirmation rather than input-type blocking
(Anthropic, OpenAI and Google computer-use docs).

## 🛡️ Safety model

deskreins gives an agent the same power you have at the keyboard. It is built to keep you informed
and able to interrupt, not to pretend the agent is sandboxed.

- **Visible.** An animated border and a status card are on screen whenever an agent acts. The card
  shows the goal, the last steps and a Stop button.
- **Interruptible.** The stop hotkey works system-wide and releases held keys. Physical input pauses
  the agent mid-action.
- **Secrets.** Typing into a password field needs your click on *Allow*. That text is typed key by key
  and never placed on the clipboard. The local action log (`%APPDATA%\deskreins\actions.jsonl`)
  redacts every typed value and is hash-chained: `deskreins log --verify` shows whether any entry was
  edited or removed.
- **Consequences, not clicks.** Agents are told to stop and ask before a final step you didn't
  explicitly request: paying, sending a message, deleting permanently, accepting terms. Set
  `confirm_consequential = true` to make it a hard rule: clicks on buttons such as *Send*, *Pay* or
  *Delete* then wait for your *Allow* in the overlay. Apps in `denied_apps` are never touched.
- **Prompt injection.** Text on the screen is untrusted, and every observation labels it as data. No
  tool can fully stop a model from being misled by what it reads, so supervise agents on sites and
  documents you don't trust.

> [!WARNING]
> Run agents with deskreins on a machine and account you are comfortable letting them use. Prefer a
> separate Windows user or a VM for unattended or experimental work.

## ⚙️ Configuration

Optional. Settings live in `%APPDATA%\deskreins\config.toml`:

```toml
stop_hotkey = "ctrl+alt+pause"
denied_apps = ["keepass.exe"]     # never touched
confirm_password_typing = true
confirm_consequential = false     # true: ask before clicking Send, Pay, Delete, Publish...
semantic_after = true             # after each action, also diff the front window's UI elements
coordinate_guard = true           # refuse a coordinate click if the screen there changed
uia_click = true                  # left-click buttons/checkboxes via UI Automation, mouse as fallback
uia_type = true                   # type into an empty text field via UI Automation, keyboard as fallback
language = "auto"                 # overlay text: auto (Windows display language), en, pt
bubble_corner = "bottom-right"
max_image_edge = 1568             # longest screenshot side sent to the model
vision = "on"                     # "off": text only, for models that cannot read images
```

For a text-only model, `deskreins install --client <name> --vision off` writes the setting into
that client's config; `observe(image=false)` skips the screenshot for one call.

## ❓ FAQ

<details>
<summary><b>Why a subagent instead of giving the tools to my main agent?</b></summary>

Screenshots and UI trees are large. A dedicated subagent keeps them out of your coding agent's
context, gets a focused prompt (observe → act → verify, done/partial/blocked), and hands back a short
report. It is the "agents as tools" pattern that Anthropic and OpenAI both recommend.
</details>

<details>
<summary><b>How is this different from other Windows MCP servers?</b></summary>

Most expose raw input. deskreins adds what an agent needs to finish real tasks and what you need to
trust it: honest post-action feedback, stale-target refusal, a loop guard, reliable text entry, an
overlay that never blinks, a stop hotkey with takeover pause, and installers that set up a proper
subagent for each harness.
</details>

<details>
<summary><b>Does it work with local or free models?</b></summary>

Yes. Any model that can call MCP tools and read images can use it. The prompts are written for weaker
models too: they state what the agent *can* do, forbid invented restrictions, and include a
persistence block so the agent doesn't stop after one step.
</details>

<details>
<summary><b>Can it click "Yes" on UAC prompts or control admin apps?</b></summary>

No. Windows runs UAC on a secure desktop that ignores synthetic input, so you click "Yes" yourself.
Windows running as administrator can't receive input from a normal process (UIPI); deskreins says so
and asks you to reopen the app normally.
</details>

<details>
<summary><b>macOS or Linux?</b></summary>

Not today. deskreins is built on Win32, UI Automation and SendInput.
</details>

## 🚧 Known limitations

- Windows only. One interactive session, the one you are logged into.
- UIA coverage depends on the app. Canvas-heavy apps (games, some Electron or Qt views) expose few
  elements, and the agent then works from the screenshot.
- Remote Desktop and virtual machine viewers forward input but hide their inner UI tree.

## 🗺️ Roadmap

The direction: every action returns evidence of what happened, by which route and with what
confidence, and a public benchmark shows what that changes for the same model.

**Shipped**
- [x] `wait_for`, `set_value`, `batch`, opt-in consequence gate, Gemini CLI installer · *0.2*
- [x] Evidence after every action: `changed` / `no_change` / `unverified`, the UI elements that
  appeared or went away, and a read-back of typed text · *0.2*
- [x] `expect` on every action, checked by the server; a batch stops at the first unmet one · *0.2*
- [x] Adaptive settle that returns as soon as the screen is stable, and a guard that refuses a
  coordinate click when the screen there changed since the observation · *0.2*
- [x] Hash-chained action log with `deskreins log --verify` and `--report` · *0.2+*
- [x] Public benchmark suite (`deskreins-bench`) and head-to-head MCP harness, including
  Windows-native prompt-injection tasks (toasts, pop-ups, documents) · *0.3*
- [x] Background actions (`click(background=True)`): UIA `Invoke`/`Toggle`/`SelectionItem`/`ExpandCollapse`,
  Win32 `PostMessage`, explicit `needs_foreground`, `invoke_menu`, UWP/UIPI checks, and route in `after:` · *0.3*
- [x] UIA event-assisted settle (`UiaEventCounter`, `wait_quiescence`) · *0.3*
- [x] OCR fallback (`Windows.Media.Ocr`) restricted to UIA gaps · *0.3*
- [x] Risk-scored confirmations and MCP elicitation helper (never form-mode for secrets) · *0.3*
- [x] Desktop prompt-injection defenses: opt-in datamarking, new-window/toast guard, cross-app provenance · *0.3*
- [x] Compact observations: tree pruning, opt-in MDL delta mode, and image hash deduplication · *0.3*
- [x] Spanish (`es`) overlay language alongside English and Portuguese · *0.3*
- [x] Bayesian + Mondrian conformal target resolver (`ConformalResolver`) and Thompson sampling
  execution bandit (`ExecutionBandit`) · *0.3*
- [x] Per-app screen fingerprints and Markov transition graph (`screen_fingerprint`, `TransitionGraph`) · *0.3*
- [x] Value-of-information screenshot gating and uncertainty-sized zoom (`voi`) · *0.3*
- [x] Statistical loop guard (`LoopGuard`: k-repeat, period-2 alternation, progress CUSUM) and
  `LocalGrounder` protocol seam · *0.3*

**Next**
- [x] Signed releases: `SHA256SUMS.txt` + GitHub build provenance attestations (`attest-build-provenance`) · *0.3.1*
- [ ] Authenticode-signed standalone binary (when a Windows code-signing certificate is configured)

Ideas and votes are welcome in [issues](https://github.com/brunnoisrael/deskreins/issues).

## 🛠️ Development

```powershell
git clone https://github.com/brunnoisrael/deskreins
cd deskreins
uv sync
uv run pytest -m "not gui"   # fast suite, no windows opened
uv run pytest -m gui         # drives a real desktop: opens Notepad and overlay windows
uv run ruff check src tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Releases are tag-driven: pushing `vX.Y.Z` publishes to PyPI
through trusted publishing and to the official MCP Registry as `io.github.brunnoisrael/deskreins`.
Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## 🙏 Acknowledgments

Built on the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk),
[PySide6](https://doc.qt.io/qtforpython-6/), [comtypes](https://github.com/enthought/comtypes) and
[Pillow](https://python-pillow.org). The design draws
on public research on computer-use agents, notably UFO2, OSWorld and the MAST failure taxonomy, and on
the computer-use guidance published by Anthropic, OpenAI and Google.

## 📄 License

[MIT](LICENSE) © Brunno Israel

<div align="center">
  <sub>If deskreins saves you clicks, a ⭐ helps others find it.</sub>
</div>
