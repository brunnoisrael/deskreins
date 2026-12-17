---
name: excel
title: Microsoft Excel
apps: excel.exe
description: Jump to cells, enter values and formulas, format, sort, save as PDF or CSV.
---
## Fast paths
- Go to a cell or range: `key("ctrl+g")` (Go To), type `B7` or `A1:D20`, `enter`. The Name Box
  (left of the formula bar) also accepts a cell or range: `set_value` it and press `enter`.
- Enter data: select the first cell, `type` the value, `key("tab")` moves right and
  `key("enter")` moves down. Several values as one `batch` of type/tab steps.
- Formulas: type them with the leading `=`, e.g. `=SUM(B2:B10)`, then `enter`.
- Save as PDF or CSV: `key("f12")` (Save As), `set_value` the file name with the full path,
  pick "Save as type", `enter`.
- Menu commands by path: `invoke_menu` does not apply (Excel uses the ribbon); use keys or
  the ribbon's `alt` key tips: `alt`, then the letters shown.

## Keys
- `ctrl+arrow` jump to the edge of data; `ctrl+shift+arrow` select to the edge;
  `ctrl+home` A1; `ctrl+end` last used cell; `shift+space` row; `ctrl+space` column.
- `f2` edit the cell; `escape` cancel the edit; `ctrl+z` undo; `ctrl+;` today's date.
- `ctrl+b`/`ctrl+i`/`ctrl+u` bold, italic, underline; `ctrl+1` Format Cells.
- `ctrl+t` make a table; `ctrl+shift+l` filters; `alt+=` AutoSum.
- `ctrl+pagedown`/`ctrl+pageup` next/previous sheet.

## Pitfalls
- While a cell is in edit mode most shortcuts do nothing: press `enter` or `escape` first.
- Cells are DataItem elements; the visible grid may expose few of them. Navigate with
  Go To instead of clicking far cells.
- A value starting with `=`, `+`, `-` or `@` becomes a formula; prefix text with `'`.
- Check results by reading the cell (select it and observe the formula bar), not by assuming.
