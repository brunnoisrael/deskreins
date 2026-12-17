---
name: notepad
title: Notepad
apps: notepad.exe
description: Write, save and open text files; tabs in the Windows 11 Notepad.
---
## Fast paths
- Write: `launch("notepad")`, then `type` the text (long text is pasted in one go).
- Save: `key("ctrl+s")` with `expect={"window": "Save as"}` for a new file; in the dialog
  `set_value` the "File name" box to a full path and press `enter`.
- Save as another name: `key("ctrl+shift+s")`. Open: `key("ctrl+o")`.

## Keys
- `ctrl+n` new tab (Windows 11) or new file; `ctrl+w` close tab; `ctrl+tab` next tab.
- `ctrl+a` select all; `ctrl+h` replace; `ctrl+f` find; `ctrl+g` go to line;
  `f5` insert date and time.

## Pitfalls
- Windows 11 Notepad restores the previous session's tabs: the new text may land in an old
  tab. `key("ctrl+n")` first for a clean tab.
- Closing with unsaved changes asks "Save / Don't save / Cancel": read the dialog.
- The title starts with `*` while there are unsaved changes; after saving, the title shows the
  file name. Check it before reporting success.
