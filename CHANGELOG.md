# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.2.0] - Unreleased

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
- Portuguese (Brazil) README.

### Changed
- Agent prompts teach the new tools and use neutral, generic examples.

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

[0.2.0]: https://github.com/brunnoisrael/deskreins/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/brunnoisrael/deskreins/releases/tag/v0.1.0
