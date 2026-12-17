---
name: word
title: Microsoft Word
apps: winword.exe
description: Write and format documents, find and replace, headings, export to PDF.
---
## Fast paths
- Write: click in the page (or `key("ctrl+end")`) and `type`; long text is pasted in one go.
- Find and replace: `key("ctrl+h")`, fill "Find what" and "Replace with" with `set_value`,
  then the "Replace All" button.
- Export to PDF: `key("f12")` (Save As), `set_value` the file name with the full path, pick
  "PDF" in "Save as type", `enter`.
- Ribbon commands: press `alt` to show key tips, then the letters shown.

## Keys
- `ctrl+b`/`ctrl+i`/`ctrl+u` bold, italic, underline; `ctrl+e`/`ctrl+l`/`ctrl+r`/`ctrl+j`
  center, left, right, justify.
- `ctrl+alt+1`/`2`/`3` Heading 1/2/3; `ctrl+shift+n` Normal style.
- `ctrl+home`/`ctrl+end` start/end of the document; `ctrl+a` select all;
  `ctrl+enter` page break; `ctrl+k` insert link; `ctrl+z` undo.

## Pitfalls
- A document opened from the internet starts in Protected View: the "Enable Editing" button
  must be pressed before typing.
- The body is a Document element; selected text formatting applies to the selection only:
  select first, then format.
- Autocorrect may change what you typed; read it back if exact text matters.
