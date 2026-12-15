# Contributing

Thanks for helping. The basics:

1. `uv sync`, then make your change with a test.
2. `uv run ruff check src tests` and `uv run pytest -m "not gui"` must pass (CI runs both on Windows).
3. Changes to input, overlay or capture: also run `uv run pytest -m gui` on a real desktop. Those tests
   open Notepad and overlay windows, so don't use the PC while they run.
4. Keep tool results plain, stable text: agents parse the leading code (`ok`, `stale_target`,
   `blocked`, ...). Changing a code or the `after:` line is a breaking change.
5. Add a line to `CHANGELOG.md`.

Agent-facing prompts live in `src/deskreins/install/templates/` and in `INSTRUCTIONS` in `server.py`.
Test prompt changes with a real agent (a weak or free model is the best test) before opening a PR.
