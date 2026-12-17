---
name: explorer
title: File Explorer
apps: explorer.exe
description: Open folders directly, select, rename, copy and move files, and the Save/Open dialogs.
---
## Fast paths
- Open a folder: `launch("C:\\path\\to\\folder")`, or a known folder: `launch("shell:Downloads")`,
  `shell:Desktop`, `shell:Personal` (Documents), `shell:My Pictures`, `shell:My Music`,
  `shell:My Video`, `shell:Recent`, `shell:Profile`.
- Go to a path inside Explorer: `key("ctrl+l")` (or `alt+d`), type the path, `key("enter")`.
  As one call: `batch` with those three steps.
- Search in the current folder: `key("ctrl+f")` or `f3`, type, `enter`.

## Keys
- `f2` rename the selected item; `delete` to the Recycle Bin; `shift+delete` deletes
  permanently (ask the user first); `ctrl+shift+n` new folder.
- `ctrl+c`, `ctrl+x`, `ctrl+v` copy, cut, paste; `ctrl+a` select all; `ctrl+z` undo.
- `alt+up` parent folder; `alt+left` back; `alt+enter` properties; `ctrl+1`..`ctrl+8` views.

## Save / Open dialogs (every app)
- The "File name" box accepts a full path: `set_value` it to `C:\\Users\\me\\report.pdf` and
  press `enter` instead of navigating folders.
- "Save as type" is a ComboBox: pick the type before saving when the extension matters.
- If a "Confirm Save As" or "replace?" dialog appears, read it before answering.

## Pitfalls
- Items in the list are ListItem elements; a double click opens them, a single click selects.
- Explorer windows share one process: use the window title (the folder name) with
  `focus_window`, not the exe.
