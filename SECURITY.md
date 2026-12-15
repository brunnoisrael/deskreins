# Security policy

deskreins lets an AI agent operate your real Windows session, with your permissions. Read the
"Safety model" section of the README before using it with untrusted content.

## Reporting a vulnerability

Please report security issues privately through
[GitHub Security Advisories](https://github.com/brunnoisrael/deskreins/security/advisories/new), not
in public issues. Include the version, the MCP client, and steps to reproduce. You should get a first
answer within a week.

Examples of what we treat as a vulnerability:
- a way to make deskreins type into a password field without the user's confirmation;
- the stop hotkey or the takeover pause failing to stop input;
- typed secrets reaching the action log, the clipboard history or a screenshot;
- `launch` running an arbitrary file or command instead of an app name or an http(s) URL.

Out of scope: a model choosing to do something harmful with the access it was given. Supervise agents,
use `denied_apps`, and keep the stop hotkey in reach.
