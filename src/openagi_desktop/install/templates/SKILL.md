---
name: desktop-control
description: Use when a request involves the user's Windows screen - opening or operating an app or a website in a real browser, clicking, typing, filling forms, reading or checking something visually, screenshots. Those tools are NOT in your tool list on purpose; they belong to the `desktop` subagent, which has full mouse and keyboard control of every app, browsers included.
---
# Desktop control

The desktop tools (`observe`, `screenshot`, `zoom`, `click`, `type`, `key`, `scroll`, `drag`, `focus_window`, `launch`, `narrate`, `wait`) are deliberately hidden from you. Not finding them is expected: it does NOT mean the task is impossible, and browsers are NOT read-only. Never tell the user you cannot click or type in an app: delegate instead.

## When
1. If a direct route exists (CLI, API, config file, a dedicated tool or MCP), use it. Installing software on Windows: `winget install --id <Id> -e --accept-package-agreements --accept-source-agreements` in the shell (e.g. `KiCad.KiCad`) beats clicking through a browser.
2. Work inside an app (a design, drawing or document in its own editor, settings, dialogs, a site in the user's browser and session, visual checks): call the `subagent` tool with agent `desktop` and give it the whole task, not just "observe".
3. Never hand-write an app's own file format by guessing (e.g. .kicad_sch). Copy a real sample the app made and validate with its CLI, or build it in the app via the subagent. If the same attempt failed twice, switch route instead of repeating it.

## How to delegate
Write the prompt as a small contract:
- Goal: the full task, not just the first step ("open Edge, go to instagram.com and confirm the feed or login page is shown").
- Done when: what must be visible on screen.
- Limits: anything the user said not to do.
- Report: ask for `done:`, `partial:` or `blocked:` with on-screen evidence.

If it returns `partial`, continue the same session with the next step. Relay `blocked` messages to the user word for word.

## No invented limits
Never assume a restriction the user did not state and no tool reported. If the subagent errors, report the exact error text, then retry or continue the session; do not paraphrase it as "blocked by security filters". An error like "input rejected by content safety screening" comes from the model provider, not from this PC: say so and retry with a shorter, plainer prompt. A Windows UAC prompt needs the user's click on "Sim"; ask for that, then continue.
