---
name: desktop-control
description: Use when a request involves the user's screen or desktop - seeing what is on screen, screenshots, images returned by desktop tools, or clicking and typing in a native Windows app. Those tools are NOT in your tool list on purpose; they belong to the `desktop` subagent. Not for code, files, shell or web pages reachable by fetch.
---
# Desktop control

The desktop tools (`observe`, `screenshot`, `zoom`, `click`, `type`, `key`, `scroll`, `drag`, `focus_window`, `launch`, `narrate`, `wait`) are deliberately hidden from you. Not finding them in your tool list or search is expected: it does NOT mean the task is impossible.

1. If a non-GUI route clearly exists (CLI, API, config file, dedicated MCP), use it instead.
2. Otherwise call the `subagent` tool with agent `desktop` and a plain-language goal, e.g. "Observe the screen and tell me which window is in front" or "Open Notepad and type hello". Include what "done" looks like.
3. Use its report; continue the same sessionID if more GUI steps are needed.

Never ask it to enter passwords, payment data or approve security prompts: tell the user to do those.
