---
name: desktop-control
description: Use when a request involves the user's Windows screen - opening or operating an app or a website in a real browser, clicking, typing, filling forms, reading or checking something visually, screenshots. Those tools are NOT in your tool list on purpose; they belong to the `desktop` subagent, which has full mouse and keyboard control of every app, browsers included.
---
# Desktop control

The desktop tools (`observe`, `screenshot`, `zoom`, `click`, `type`, `key`, `scroll`, `drag`, `focus_window`, `launch`, `narrate`, `wait`) are deliberately hidden from you. Not finding them is expected: it does NOT mean the task is impossible, and browsers are NOT read-only. Never tell the user you cannot click or type in an app: delegate instead.

## When
1. If a direct route exists (CLI, API, config file, a dedicated tool or MCP), use it.
2. Otherwise, for anything that needs the real screen (native apps, a site in the user's own browser and session, dialogs, settings, visual checks), call the `subagent` tool with agent `desktop`.

## How to delegate
Write the prompt as a small contract:
- Goal: the full task, not just the first step ("open Edge, go to instagram.com and confirm the feed or login page is shown").
- Done when: what must be visible on screen.
- Limits: anything the user said not to do.
- Report: ask for `done:`, `partial:` or `blocked:` with on-screen evidence.

If it returns `partial`, continue the same session with the next step. Relay `blocked` messages to the user as they are.

Passwords, payments, purchases and sending messages: the user decides; let the subagent ask, or ask the user yourself.
