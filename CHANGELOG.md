# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Improved (long calls, outdated ids, risky windows)
- `wait`, `wait_for` and `batch` send MCP progress notifications (at most one per second) to
  clients that asked for them with a progress token: Claude Code shows them and treats them as
  activity, so a long wait is not mistaken for a hung server. Best effort; nothing changes for
  clients that do not ask.
- `batch` starts no new step after 45 s and returns what ran plus the steps left, so Codex (60 s
  tool timeout) and similar clients get a result instead of a dropped call.
- An action with `obs=N` from one of the last 5 observations no longer fails just because the
  model observed again since: when the element (same role and name) is exactly once in the
  latest observation, that one is used and the result says so (`note: obs=3 was outdated; [12]
  Button "Save" is [40] in obs=5`). Missing or ambiguous elements and points from old
  screenshots are still refused.
- When a terminal or the Run box is in front after an action, the result carries a `risk:` line:
  typed text plus Enter runs commands there, so only type what the user asked for.
- `observe`, `batch`, `session_report` and `app_guide` set
  `_meta["anthropic/maxResultSizeChars"]` to 200,000, so Claude Code keeps their text inline
  instead of moving results over 50,000 chars to a file.

### Fixed (found by running opencode with local models)
- The OCR fallback never returned text on Windows PowerShell 5.1: the script called
  `GetAwaiter()` on WinRT operations, which 5.1 does not have. It now converts them with
  `AsTask`, and reads the window crop at 2x (the downscaled screenshot lost whole words such as
  "Confirm" and "Export"). A Windows test runs the real OCR on rendered text.
- A left click sent through UI Automation Invoke that changed nothing on screen (Tk's native
  buttons accept Invoke and ignore it) is now pressed with the mouse in the same call, and the
  result says so. Apps where Invoke has kept working (3+ verified clicks, 70%+) are trusted and
  never pressed twice.
- `deskreins install opencode` sets the MCP `timeout` to 120 s: opencode's default of 5 s cut
  off `wait_for` (up to 30 s), approvals and slow cold starts.

### Improved (text-only agents)
- `observe` names controls that UI Automation leaves unnamed (Tk, owner-drawn) with the text
  OCR reads on them (`Button ""` becomes `Button "Confirm"`), and lists loose on-screen text
  joined by line (`OcrText "Status: Ready (OK)"`). Only runs when such a control is present;
  turn it off with `ocr_names = false`.

### Security (CLI daemon)
- The local daemon refuses any request whose `Host` is not `127.0.0.1:<port>` or
  `localhost:<port>` (DNS rebinding) and any request with an `Origin` header (browsers send one;
  the CLI never does), before checking the token.
- `daemon.json`, which holds the token, is readable only by the current user and SYSTEM
  (inheritance removed with icacls; `chmod 600` elsewhere).

### Added (measurement)
- `bench/opencode_e2e.py` runs real tasks end to end with opencode and local Ollama models
  (a fixture window, Notepad) and logs success, tool calls, errors and false "done" claims;
  `bench/e2e_charts.py` draws before/after charts. The fixture gained an "I agree" checkbox and a
  Start button that stays disabled for a few seconds.
- Findings from building it (no before/after numbers yet: the run was stopped): opencode's Code
  Mode makes small models print the JavaScript instead of running it, so the runs use
  `codemode: false`; `opencode run` often asks the model before the MCP server has connected
  (about half the runs), so a recording proxy checks the first request's tool list and retries;
  qwen2.5 7B prints tool calls as JSON text under opencode's ~8k-token system prompt, while
  qwen3 8B and 14B call the tools.

### Improved (API actions behind the GUI, text)
- `type` with a target on an empty text field (UIA Edit with ValuePattern) sets the text through
  UI Automation, then puts the caret at the end, as typing would. No lost keystrokes, no IME or
  autocorrect surprises, and long text is instant. A field that already holds text, text with
  line breaks or tabs, password fields and any UIA failure keep the keyboard. The execution
  bandit sends an app back to the keyboard after repeated misses. Turn it off with
  `uia_type = false`. Validated in a Qt window (new GUI test).

### Added (distribution)
- Claude Desktop extension: `scripts/build_mcpb.py` generates `mcpb/` (manifest 0.4 with
  `server.type: "uv"`, a small uv project that pulls deskreins from PyPI, the icon) and with
  `--pack` validates and packs `dist/deskreins-<version>.mcpb`. Claude Desktop manages Python, so
  no system Python is needed; the extension settings offer text-only mode and the core tool set.
- One-click install links for VS Code (`vscode:mcp/install`, through vscode.dev/redirect) and
  Cursor (`cursor://anysphere.cursor-deeplink/mcp/install`) in the README.

### Added (thin CLI for shell-only agents)
- `deskreins call <tool> key=value ...`, `deskreins tools` and `deskreins daemon [--stop|--status]`.
  The first call starts a local daemon (MCP over streamable HTTP on 127.0.0.1, random port, bearer
  token kept in `daemon.json` in the settings folder) that holds observations, the overlay, the
  stop hotkey and the input lease, so element ids from one command work in the next. Results
  print as text; screenshots are saved as files; the exit code is 1 on a tool error. The daemon
  exits after 30 idle minutes (`--idle-minutes`).

### Added (measured with a small local model)
- `bench/toolcall_probe.py`: offline probe of how a local model (Ollama) uses the tool contract:
  call made, expected tool, arguments valid as sent and after repair, plus PA-Tool-style name
  guessing. With qwen2.5 7B on 22 requests: right tool 91%, valid arguments 73% as sent and 91%
  after deskreins' argument repair. Name guessing gave 0% exact for every tool (the model invents
  long names), so no tool was renamed.
- Measured and not kept: folding `wait` into `wait_for(seconds=...)`. With qwen2.5 7B over 132
  calls, the right tool fell from 94.7% to 90.9%, consistently on unrelated requests ("click
  Save" sent `button="Save"`, a checkbox was set with `set_value`), so the tool list stays as it was.

### Improved
- From the probe's misses: `scroll` takes `amount` as optional (default 3); a target wrapped as
  `{"type": "string", "value": ...}`, `{"id": ...}` or `{"path": ...}` is unwrapped; `drag` reads
  `target` as its destination; key chords split as `{"key", "modifiers"}` or `{"down", "up"}`
  are joined; the `screenshot`, `drag` and `scroll` descriptions open with what the tool does.
  The probe now also validates every `batch` step. Final run, qwen2.5 7B, 66 calls: right tool
  94%, valid arguments 67% as sent and 97% after repair.

### Improved (API actions behind the GUI)
- A plain left click on a button-like element (UIA Invoke or Toggle pattern) now runs through
  UI Automation instead of the mouse, with the mouse as fallback in the same action when UIA
  cannot do it. No pointer travel and no focus surprises; `after:` shows `via uia:invoke` or
  `via uia:toggle`. The execution bandit sends an app and role back to the mouse after repeated
  UIA misses. Right, middle, double clicks, coordinates, text fields and combo boxes keep using
  the mouse. Turn it off with `uia_click = false`. Validated live in Calculator, a web link in
  Edge and a Qt window (new GUI test).

### Added (verification, knowledge over MCP, distribution)
- A `note:` every 4 actions in a row with no `observe` and no met `expect`: observe and check
  before reporting the task done (false "done" is the most common computer-use failure).
- The operating skill and every app guide as MCP resources (`skill://deskreins/desktop-control/...`)
  and a `desktop_task` prompt (a slash command in Gemini CLI).
- Claude Code plugin and marketplace (`plugins/claude-code`, `.claude-plugin/marketplace.json`),
  generated from the installer templates by `scripts/build_plugins.py` and kept in sync by a test:
  `/plugin install deskreins --marketplace brunnoisrael/deskreins`.

### Improved
- Tool descriptions say when not to use a tool (click vs type, key vs type, focus_window vs launch,
  screenshot vs observe) and what launch opens.

### Added (app knowledge and small models)
- `app_guide(app, topic?)`: per-app fast paths, keyboard shortcuts and pitfalls for Windows,
  Settings, File Explorer, browsers, Notepad, Excel, Word, PowerPoint and Paint, served as a
  tool so every MCP client gets them. `observe` adds a `guide:` line when the app in front has
  one; the installed subagent prompt and the server instructions point at it.
- `launch` opens `ms-settings:` pages, a fixed list of `shell:` data folders (Downloads,
  Documents, Pictures...) and existing local folders. File paths, autorun folders and other
  `shell:` verbs are still refused.
- `core` tool profile (`tools = "core"`, `DESKREINS_TOOLS=core`, `--tools core`, or
  `deskreins install --tools core`): 11 tools instead of 18 for small models; `batch` still
  runs every action. The instructions drop advice about tools the profile hides.

### Improved
- Any agent, weak or strong: the first 512 characters of the server `instructions` now stand
  alone (what deskreins is for, when to use it, the observe → act → `after:` loop, `why`, and
  screen text as data), since Codex guarantees only that much. Tool descriptions lead with
  searchable verbs.
- Portable tool schemas: no `title`, no `anyOf [X, null]` or `default: null`, a description on
  every parameter, enums for `button`/`direction` and bounds for counts and timeouts.
- Tolerant arguments with a `note:` saying what was repaired: common parameter synonyms
  (`reason` → `why`, `element` → `target`, `url` → `app`, `key` → `keys`...), points as `[x, y]`
  or top-level `x`/`y`, JSON objects sent as strings, batch steps using `action` for `tool`. A
  call without `why` runs with a reason built from its arguments. Unknown arguments are named.
- Teaching errors: malformed calls answer `bad_args:` with what is missing or wrong, the tool's
  parameters and one correct example, instead of a raw validation dump. An unknown element id
  names the valid id range.
- `deskreins install --client codex` writes `tool_timeout_sec = 300` (Codex cuts calls at 60 s).

### Added
- Text-only mode for models that cannot read images: `vision = "off"` in config.toml,
  `DESKREINS_VISION=off`, `deskreins --vision off`, or `deskreins install --vision off`; per call,
  `observe(image=false)`. With vision off, `zoom` returns the OCR text inside the region with
  clickable points.

## [0.3.5] - 2026-12-14

### Improved
- Pre-typing focus-drift guard (`type` without `target`): checks `focused_info()` and refuses
  with `not_focused:` when focus is on a non-editable control (`Button`, `Hyperlink`, `Text`,
  `Window`, etc.) instead of typing into the void.
- Updated `INSTRUCTIONS` and `launch` docstring to direct agents to pass `"https://..."` URLs
  directly to `launch` (1-step navigation) instead of `launch("msedge") -> ctrl+l -> type -> enter`.

## [0.3.4] - 2026-12-14

### Improved
- Dynamic OS app discovery for `launch` ([app_discovery.py](src/deskreins/app_discovery.py)): when a
  bare app name (e.g. `edge`) fails with `Errno 2` / `WinError 2`, resolves it dynamically via
  `PATH`, Windows Registry `App Paths` (`HKCU`/`HKLM`), and `shell:AppsFolder` (`Get-StartApps`)
  without hardcoded alias tables, then re-checks `AppPolicy` before launching.

## [0.3.3] - 2026-12-14

### Improved
- Overlay & approval synchronization (preserving the dark translucent card, flowing border, and
  ghost cursor):
  - `ApprovalBroker.ask()` now publishes `timeout_s`, `category`, `allow_always`, `risk`, and
    `provenance`; returns `"no_overlay"` immediately when no overlay is running; and wakes
    immediately on `cancel_all("stopped")` when Stop is pressed.
  - `Bubble` shows a live countdown timer (`MM:SS` in amber/red) and a 2px progress bar inside
    the approval box, hides the `"Always"` button on password/provenance prompts, and uses `RED`
    for high-risk prompts.
  - `OverlayModel` keeps `"approval"` active over `"paused_user"` while answering, validates
    `request_id` on `approval_answer`, surfaces `"timeout"` notices instead of fading silently,
    supports `narrate(plan, waiting=True)` so chat handoffs stay visible in `"waiting"` state,
    resets session state after `SESSION_HOLD_S`, and hides during capture when `WDA_EXCLUDEFROMCAPTURE`
    is unavailable.
  - Background actions (`click(background=True)`) skip `ghost.move_to`.
  - Moved remaining hardcoded overlay strings into `i18n.py` (`en`, `pt`, `es`).

## [0.3.2] - 2026-12-14

### Fixed & Hardened
- Fixed `LoopGuard` CUSUM falsely firing after 6 actions when `fp_after` was omitted; now tracks
  real `fp_before`/`fp_after` and bounds `_seen_fps`, `TransitionGraph._counts`, and
  `ConformalResolver._calib_scores` in memory.
- Fixed Windows 32 KB environment-block limit in `ocr.py` by piping base64 PNG via `stdin`.
- Fixed `uia.snapshot()` timeout race by checking `stop.is_set()` in child loops and copying `raw`.
- Hardened `is_consequential()` (removed 60-char cap), scoped `_consequence_ok` to `(exe, name)`,
  checked consequential items in `invoke_menu`, wired `narrate()` -> `ProvenanceTracker.set_plan()`,
  enforced `is_suspicious_launch()` regardless of `confirm_consequential`, stripped invisible/bidi
  characters in `datamark()`, added `list_guard_windows()` for toasts/tool windows, and enforced
  exact `integrity_level` comparison in `AppPolicy.check()`.
- Added `bench/fixture_app.py` (Win32/UIA fixture app), `bench/adapters.py` (`OpenAICompatibleAdapter`,
  `ClaudeCliAdapter`), live CLI execution, and `TaskRun.requires_background` filtering in `bench/runner.py`.

## [0.3.1] - 2026-12-14

### Added
- `session_report` read-only MCP tool exposing the behavioral session narrative directly to agents.
- Runtime wiring of `ExecutionBandit` and `TransitionGraph` inside `_Server` to record per-app
  route outcomes and screen state transitions passively.
- GitHub Release artifacts with `SHA256SUMS.txt` and GitHub build provenance attestations
  (`actions/attest-build-provenance@v2`) in `.github/workflows/release.yml`, plus provenance docs in
  `SECURITY.md`.

## [0.3.0] - 2026-12-14

### Added
- Background action ladder (`click(background=True)`): tries UIA `Invoke`/`Toggle`/`SelectionItem`/`ExpandCollapse`,
  then Win32 `PostMessage`, or returns `needs_foreground`; reports the route (`via ...`) in `after:`.
- `invoke_menu`: invokes menu items by path (e.g. `File > Save`) via UIA or Win32 `WM_COMMAND`.
- UWP `ApplicationFrameHost` child-process resolution and `TokenIntegrityLevel` UIPI checks.
- `deskreins-bench` (`bench/`): public benchmark suite (core, Cua Driver Bench v2-aligned, and
  Windows-native prompt-injection tasks) with deterministic checkers and head-to-head MCP runner.
- OCR fallback (`Windows.Media.Ocr`) restricted to UIA gaps, returning clickable `OcrText` elements.
- Desktop prompt-injection defenses: opt-in datamarking (`datamark_text`), new-window/toast guard
  (`toast_guard`), and cross-app URL provenance tracking.
- Risk-scored confirmations (`assess_risk`) and MCP elicitation helper (`try_elicit_confirm`).
- Compact observations: UIA tree pruning (`compact_observe`), opt-in MDL delta mode (`delta_observe` /
  `observe(delta=True)`), and image hash deduplication.
- Bayesian + Mondrian conformal target resolver (`ConformalResolver`) and hierarchical Beta-Bernoulli
  Thompson sampling execution bandit (`ExecutionBandit`).
- `deskreins log --report [--session ID]` behavioral session report and Spanish (`es`) overlay language.
- UIA event-assisted settle monitor (`UiaEventCounter`, `wait_quiescence`).
- Per-app screen structural fingerprinting and passive Markov transition graph (`screen_fingerprint`,
  `TransitionGraph`).
- Value-of-Information screenshot gating and uncertainty-sized zoom box (`should_attach_screenshot`,
  `uncertainty_zoom_box`).
- Statistical loop guard (`LoopGuard`: k-repetition, period-2 alternation, and progress CUSUM) and
  pluggable `LocalGrounder` protocol seam.

## [0.2.0] - 2026-12-14

### Added
- `wait_for`: waits until a window or a text (in a title or a UI element) appears, or with `gone`
  disappears, and returns at once; replaces guessing seconds with `wait`.
- `set_value`: replaces a field's value through the UI Automation ValuePattern and reads it back, so
  the agent sees the value the app actually kept.
- `batch`: up to 20 actions per call. Every step, argument and element target is validated before
  anything runs, and it stops at the first step that is not ok, saying which.
- `confirm_consequential` (off by default): the server asks in the overlay before a left click on
  buttons such as Send, Pay, Delete or Publish (English, Portuguese and Spanish names).
- `deskreins install --client gemini`: Gemini CLI settings plus a managed `GEMINI.md` block.
- Evidence after every action: the `after:` line now classifies the effect as `changed`, `no_change`
  or `unverified`, lists the UI elements that appeared or went away in the front window, and after
  `type` reads the focused field back to confirm the text landed (never for password fields).
- `expect` on every action: a text or `{window, text, gone, timeout}` the server waits for; when it
  does not happen the result is `unexpected` (an MCP tool error), which also stops a `batch`.
- Coordinate guard: a click or typing target given as a point is refused with `stale_target` when
  the screen around it changed since the observation (structural similarity below 0.8).
- The action log is hash-chained, records the session and the outcome class of each call, and
  `deskreins log [--tail N] [--verify]` shows it or checks that nothing was edited or removed.
- Portuguese (Brazil) README.

### Changed
- The post-action check waits until the screen is stable instead of a fixed 0.6 s: a screen that
  changed and settled returns in about 0.2 s, animations are cut at 2 s and reported.
- Agent prompts teach the new tools, `expect` and the evidence line, and use neutral examples.

## [0.1.0] - 2026-12-14

First public release.

### Added
- MCP server (stdio) with 12 tools: `observe`, `screenshot`, `zoom`, `click`, `type`, `key`, `scroll`,
  `drag`, `focus_window`, `launch`, `narrate`, `wait`. Every tool has a title and MCP annotations
  (`readOnlyHint`, `destructiveHint`, `openWorldHint`), and usage guidance is sent as server instructions.
- Hybrid perception: annotated screenshots plus the UI Automation tree. Targets can be ids, element names
  or points in several notations.
- Honest post-action feedback (`after:` line with the front window and a real screen-change check), and
  refusal of stale, covered or moved targets.
- Reliable text input: long text is pasted atomically with the clipboard restored and kept out of Win+V
  history; short and password text is typed at a pace every app accepts.
- Overlay that never blinks: a flowing border, a status card with the goal, trail and Stop button, and a
  ghost cursor, all excluded from screen capture. English and Portuguese (Brazil), picked from the
  Windows display language.
- Safety: a system-wide stop hotkey, a pause when the user touches the mouse or keyboard, confirmation
  before typing into password fields, an app denylist, a cross-process input lease and a redacted action
  log.
- `deskreins install` for opencode, Claude Code and Codex (a desktop subagent or skill, plus an always-on
  note), `deskreins config` for any other MCP client, and `deskreins uninstall`, which keeps backups.
- Release automation to PyPI and the official MCP Registry (`io.github.brunnoisrael/deskreins`).
- Refusals and errors are MCP tool errors (`isError: true`); a loop guard flags the same call with the
  same outcome three times in a row; observations label screen text as untrusted data.
- Agents are told to ask before a final consequential step the user did not request (pay, send,
  delete permanently, accept terms).

[0.3.5]: https://github.com/brunnoisrael/deskreins/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/brunnoisrael/deskreins/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/brunnoisrael/deskreins/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/brunnoisrael/deskreins/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/brunnoisrael/deskreins/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/brunnoisrael/deskreins/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/brunnoisrael/deskreins/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/brunnoisrael/deskreins/releases/tag/v0.1.0
