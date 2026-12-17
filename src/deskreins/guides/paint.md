---
name: paint
title: Paint
apps: mspaint.exe
description: Draw with drag, pick tools and colors, resize, save as PNG or JPG.
---
## Fast paths
- Draw: pick the tool (Brushes, Shapes) by clicking it, then `drag` on the canvas between
  points. Several strokes: one `batch` of drag steps.
- Resize the image: `key("ctrl+w")` (Resize and Skew), set the values, `enter`.
- Save as a type: `key("f12")` (Save As), `set_value` the file name with the full path,
  pick the type, `enter`.

## Keys
- `ctrl+n` new; `ctrl+o` open; `ctrl+s` save; `ctrl+z`/`ctrl+y` undo/redo;
  `ctrl+a` select all; `delete` clears the selection; `ctrl+plus`/`ctrl+minus` zoom.

## Pitfalls
- The canvas is one Pane element: draw with point targets {"x", "y"} inside it, taken from
  the latest observe.
- Text tool: click the canvas once to place a box, then `type`; click outside to commit.
