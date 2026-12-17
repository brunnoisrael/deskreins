---
name: windows
title: Windows shell
apps: explorer.exe, shellexperiencehost.exe, searchhost.exe, startmenuexperiencehost.exe
description: Start, Run, search, the taskbar and the shortcuts that work in every app.
---
## Fast paths
- Open an app: `launch("notepad")`, `launch("msedge")`, `launch("calc")`. Faster and surer than
  clicking Start and searching.
- Open a web page: `launch("https://...")` opens it in the default browser in one step.
- Open a Settings page directly: `launch("ms-settings:display")` (see `app_guide("settings")`).
- Open a folder: `launch("C:\\Users")` or a known folder such as `launch("shell:Downloads")`
  (see `app_guide("explorer")`).

## Keys that work everywhere
- `win+r` Run box; `win+e` File Explorer; `win+i` Settings; `win+d` show desktop;
  `win+s` search; `win+v` clipboard history; `win+shift+s` screen snip; `ctrl+shift+esc`
  Task Manager.
- `alt+tab` switch windows (prefer `focus_window`); `alt+f4` close the front window;
  `win+up` maximize, `win+down` restore or minimize.
- In dialogs: `enter` presses the default button, `escape` cancels, `tab`/`shift+tab` move
  between fields, `alt+<underlined letter>` presses that button.

## Pitfalls
- `observe` lists elements of the FRONT window only. If the front window is your own terminal
  or chat, `focus_window` the target app first.
- A UAC prompt ("Do you want to allow this app...") runs on the secure desktop: it cannot be
  seen or clicked. Ask the user to answer it.
- Notifications (toasts) can cover buttons for a few seconds; `wait_for(text=..., gone=true)`
  or observe again.
