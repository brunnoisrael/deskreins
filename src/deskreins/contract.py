"""The tool contract every agent sees, written for the weakest one.

Three jobs, all pure functions so they can be tested without a desktop:

* `polish_schema`: flat, portable JSON schemas. Pydantic writes `Optional[X]` as
  `anyOf: [X, null]` with `default: null`; Gemini CLI strips defaults inside `anyOf`, Kiro and
  OpenAI-style strict validators dislike it, and every `title` is noise a small model reads.
  Each parameter also gets a one-line description, enums and bounds.
* `normalize_args`: accept what a model plausibly meant. Parameter synonyms (`reason` for
  `why`, `element` for `target`, `url` for `app`...), JSON objects sent as strings, points sent
  as `[x, y]` or as top-level `x`/`y`. Every repair is reported back as a `note:` so the model
  learns the real name.
* `teach_validation_error`: turn a Pydantic validation error into a `bad_args:` answer that
  names the problem, lists the tool's parameters and shows one correct call.
"""
from __future__ import annotations

import json
from typing import Any

TARGET_DOC = ('element id from the last observe (e.g. 12), its exact name ("Save"), or a '
              'point {"x": 100, "y": 200} in screenshot coordinates')
WINDOW_DOC = "a window: part of its title, its exe name (notepad.exe) or its hwnd"
EXPECT_DOC = ('optional check: a text that should appear, or {"window": "...", "text": "...", '
              '"gone": true, "timeout": 5}; the answer is `unexpected` if it does not happen')
OBS_DOC = "the obs=<n> number of the observe your ids come from; stale ids are refused"
REGION_DOC = 'rectangle {"x1": 0, "y1": 0, "x2": 400, "y2": 300} in screenshot coordinates'

# (tool, param) wins over (None, param).
PARAM_DOCS: dict[tuple[str | None, str], str] = {
    (None, "why"): "one sentence: what this step does and why; shown to the user",
    (None, "obs"): OBS_DOC,
    (None, "target"): TARGET_DOC,
    (None, "expect"): EXPECT_DOC,
    (None, "window"): WINDOW_DOC,
    (None, "region"): REGION_DOC,
    ("observe", "window"): "optional; " + WINDOW_DOC + ", to look at that window's monitor",
    ("observe", "delta"): "true: only what changed since the last observe, when smaller",
    ("observe", "image"): "false: text only, no screenshot (fewer tokens)",
    ("screenshot", "monitor"): "optional monitor index (0 = primary); default all monitors",
    ("click", "button"): "mouse button",
    ("click", "count"): "1 = click, 2 = double click, 3 = triple click",
    ("click", "background"): "true: act through UI Automation without moving the mouse",
    ("type", "text"): "the text to type, any Unicode",
    ("type", "target"): "optional; " + TARGET_DOC + "; clicked first. Default: focused field",
    ("key", "keys"): 'one key or chord: "enter", "ctrl+s", "alt+f4", "win+r", "shift+tab"',
    ("scroll", "direction"): "scroll direction",
    ("scroll", "amount"): "mouse wheel notches, default 3",
    ("scroll", "target"): "optional; where to scroll: " + TARGET_DOC,
    ("drag", "start"): "drag from: " + TARGET_DOC,
    ("drag", "end"): "drag to: " + TARGET_DOC,
    ("launch", "app"): 'app name ("notepad", "msedge", "calc"), a shell:AppsFolder\\... id, '
                       'or a web page URL "https://..."',
    ("wait_for", "window"): "optional; wait for this window: " + WINDOW_DOC,
    ("wait_for", "text"): "optional; wait for this text in the window title or UI elements",
    ("wait_for", "gone"): "true: wait for it to disappear instead",
    ("wait_for", "timeout"): "seconds, at most 30",
    ("wait_for", "seconds"): "a fixed pause of this many seconds (at most 30) when there is no "
                             "window or text to wait for",
    ("set_value", "text"): "the new full value; empty clears the field",
    ("invoke_menu", "path"): 'menu path: "File > Save" or ["File", "Save"]',
    ("invoke_menu", "window"): "optional; " + WINDOW_DOC + ". Default: the front window",
    ("batch", "steps"): 'actions in order, each {"tool": "click", ...its arguments}; '
                        'tools: click, type, key, scroll, drag, set_value, invoke_menu, '
                        'focus_window, launch, wait_for',
    ("narrate", "plan"): "your short plan, shown on screen",
    ("narrate", "waiting"): "true while you wait for the user's answer in chat",
    ("session_report", "session"): "optional session id; default the current one",
    ("app_guide", "app"): 'app name or exe ("excel", "browser", "settings"); omit for the list',
    ("app_guide", "topic"): 'optional section: "fast paths", "keys", "pitfalls"',
    ("wait", "seconds"): "seconds to pause, at most 30",
}
ENUMS: dict[tuple[str, str], list[str]] = {
    ("click", "button"): ["left", "right", "middle"],
    ("scroll", "direction"): ["up", "down", "left", "right"],
}
BOUNDS: dict[tuple[str, str], dict[str, Any]] = {
    ("click", "count"): {"minimum": 1, "maximum": 3},
    ("scroll", "amount"): {"minimum": 1, "maximum": 50},
    ("wait_for", "timeout"): {"minimum": 0, "maximum": 30},
    ("wait_for", "seconds"): {"minimum": 0, "maximum": 30},
    ("wait", "seconds"): {"minimum": 0, "maximum": 30},
    ("batch", "steps"): {"minItems": 1, "maxItems": 20},
}
# One correct call per tool, shown when a call is malformed.
EXAMPLES: dict[str, str] = {
    "observe": "observe()",
    "screenshot": "screenshot()",
    "zoom": 'zoom(region={"x1": 0, "y1": 0, "x2": 400, "y2": 300})',
    "click": 'click(target=12, why="open the File menu", obs=3)',
    "type": 'type(text="hello", why="write the greeting", target=7)',
    "key": 'key(keys="ctrl+s", why="save the file")',
    "scroll": 'scroll(direction="down", amount=5, why="see more results")',
    "drag": 'drag(start=4, end={"x": 600, "y": 300}, why="move the file to the folder")',
    "focus_window": 'focus_window(window="notepad.exe", why="bring Notepad to the front")',
    "launch": 'launch(app="https://example.com", why="open the page")',
    "wait_for": 'wait_for(window="Save As", why="wait for the save dialog", timeout=10)',
    "set_value": 'set_value(target=9, text="Lisbon", why="fill the city field")',
    "invoke_menu": 'invoke_menu(path="File > Save", why="save the document")',
    "batch": 'batch(steps=[{"tool": "key", "keys": "ctrl+l"}, {"tool": "type", "text": '
             '"example.com"}, {"tool": "key", "keys": "enter"}], why="go to example.com")',
    "narrate": 'narrate(plan="Open Notepad, write the note, save it")',
    "session_report": "session_report()",
    "wait": 'wait(seconds=2, why="let the page finish loading")',
    "app_guide": 'app_guide(app="excel", topic="fast paths")',
}

# Names models commonly use instead of the real parameter (canonical -> synonyms). A synonym is
# applied only when the tool has the canonical parameter, does not have the synonym as a real
# parameter, and the call did not already pass the canonical one.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "why": ("reason", "explanation", "rationale", "purpose", "intent", "because", "description"),
    "target": ("element", "element_id", "elementId", "id", "ref", "index", "elem", "target_id",
               "control", "name", "label", "point"),
    "text": ("value", "content", "string", "input", "txt"),
    "keys": ("key", "shortcut", "hotkey", "combo", "keystroke", "chord", "keys_combo"),
    "app": ("url", "application", "program", "uri", "exe", "name", "path"),
    "window": ("title", "window_title", "hwnd", "window_name"),
    "direction": ("dir",),
    "amount": ("clicks", "notches", "lines", "times", "count", "steps_count"),
    "start": ("from", "source", "src", "from_target", "start_target"),
    "end": ("to", "destination", "dest", "to_target", "end_target", "target", "drop_target"),
    "seconds": ("duration", "time", "secs", "delay", "sec"),
    "timeout": ("timeout_s", "timeout_seconds", "max_wait", "seconds"),
    "path": ("menu", "menu_path", "item", "items", "menu_item"),
    "steps": ("actions", "commands", "sequence", "calls"),
    "plan": ("text", "message", "narration", "status"),
    "count": ("clicks", "times"),
    "button": ("mouse_button",),
}
_STEP_TOOL_KEYS = ("action", "op", "name", "type", "tool_name", "command")
_POINT_PARAMS = ("target", "start", "end")


def _clean(node: Any) -> Any:
    """Drop titles and `additionalProperties: true`; collapse `anyOf [X, null]` to X."""
    if isinstance(node, list):
        return [_clean(n) for n in node]
    if not isinstance(node, dict):
        return node
    out = {k: _clean(v) for k, v in node.items()
           if k != "title" and not (k == "additionalProperties" and v is True)}
    if isinstance(out.get("anyOf"), list):
        branches = [b for b in out["anyOf"] if b != {"type": "null"}]
        if len(branches) < len(out["anyOf"]):
            if out.get("default", 0) is None:
                del out["default"]
            if len(branches) == 1:
                del out["anyOf"]
                out = {**branches[0], **out}
            else:
                out["anyOf"] = branches
    return out


def polish_schema(tool: str, schema: dict) -> dict:
    """A flat, documented copy of a tool's input schema (see the module docstring)."""
    out = _clean(schema)
    props = out.get("properties", {})
    for name, prop in props.items():
        doc = PARAM_DOCS.get((tool, name)) or PARAM_DOCS.get((None, name))
        if doc and "description" not in prop:
            prop["description"] = doc
        if (tool, name) in ENUMS:
            prop["enum"] = ENUMS[(tool, name)]
        prop.update(BOUNDS.get((tool, name), {}))
    out["type"] = "object"
    return out


# -- argument normalization ---------------------------------------------------------------
def _maybe_json(value: Any, want: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        t = value.strip()
        if t[:1] in want:
            try:
                return json.loads(t)
            except ValueError:
                return value
    return value


def _as_point(value: Any) -> Any:
    value = _maybe_json(value, ("{", "["))
    # {"type": "string", "value": "Save"} or {"id": 12}: a wrapped target from a schema echo.
    if isinstance(value, dict) and "x" not in value:
        for key in ("value", "id", "name", "element", "path", "label", "text"):
            if key in value and len(value) <= 2:
                return value[key]
    if (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)):
        return {"x": value[0], "y": value[1]}
    return value


def _schema_types(prop: dict) -> set[str]:
    if "type" in prop:
        t = prop["type"]
        return set(t) if isinstance(t, list) else {t}
    return {b.get("type") for b in prop.get("anyOf", []) if isinstance(b, dict)}


def normalize_args(tool: str, args: dict, params: dict[str, dict],
                   step_params: dict[str, dict[str, dict]] | None = None,
                   drop_unknown: bool = True) -> tuple[dict, list[str]]:
    """Return (arguments the tool will accept, notes for the model). `params` is the tool's
    schema `properties`; `step_params` gives the same for each tool a batch step may name.
    Batch steps keep unknown arguments (drop_unknown=False): the batch then refuses the whole
    sequence before anything runs, which is safer than running a step without them."""
    args = dict(args or {})
    notes: list[str] = []
    for canon, syns in SYNONYMS.items():
        if canon not in params or canon in args:
            continue
        for syn in syns:
            if syn in args and syn not in params:
                args[canon] = args.pop(syn)
                notes.append(f"read `{syn}` as `{canon}`")
                break
    # A chord split into parts: {"key": "l", "modifiers": ["ctrl"]} or {"down": "l", "up": "l"}.
    if "keys" in params and "keys" not in args and "down" in args:
        args["keys"] = args.pop("down")
        args.pop("up", None)
        notes.append("read `down` as `keys`")
    if "keys" in params and "modifiers" in args and "modifiers" not in params:
        mods = args.pop("modifiers")
        mods = [mods] if isinstance(mods, str) else [str(m) for m in mods or []]
        if args.get("keys"):
            args["keys"] = "+".join([*mods, str(args["keys"])])
            notes.append("joined `modifiers` into `keys`")
    # A point given as top-level x/y.
    if ("target" in params and "target" not in args and "x" in args and "y" in args
            and "x" not in params):
        args["target"] = {"x": args.pop("x"), "y": args.pop("y")}
        notes.append('read x/y as target={"x", "y"}')
    for name in _POINT_PARAMS:
        if name in params and name in args:
            fixed = _as_point(args[name])
            if fixed is not args[name]:
                args[name] = fixed
    for name, prop in params.items():
        if name not in args or name in _POINT_PARAMS:
            continue
        types = _schema_types(prop)
        if "object" in types or "array" in types:
            value = args[name]
            fixed = _maybe_json(value, ("{", "[") if "string" not in types else
                                ("{",) if "object" in types else ("[",))
            if name == "region" and isinstance(fixed, (list, tuple)) and len(fixed) == 4:
                fixed = dict(zip(("x1", "y1", "x2", "y2"), fixed, strict=True))
            if fixed is not value:
                args[name] = fixed
                notes.append(f"parsed `{name}` from a JSON string" if isinstance(value, str)
                             else f"read `{name}` as {{x1, y1, x2, y2}}")
    if tool == "batch" and step_params and isinstance(args.get("steps"), list):
        steps = []
        for i, step in enumerate(args["steps"], 1):
            step = _maybe_json(step, ("{",))
            if isinstance(step, dict):
                step = dict(step)
                if "tool" not in step:
                    for k in _STEP_TOOL_KEYS:
                        if step.get(k) in step_params:
                            step["tool"] = step.pop(k)
                            notes.append(f"step {i}: read `{k}` as `tool`")
                            break
                inner = step_params.get(step.get("tool"))
                if inner is not None:
                    body = {k: v for k, v in step.items() if k != "tool"}
                    body, inner_notes = normalize_args(step["tool"], body, inner,
                                                       drop_unknown=False)
                    step = {"tool": step["tool"], **body}
                    notes += [f"step {i}: {n}" for n in inner_notes]
            steps.append(step)
        args["steps"] = steps
    unknown = [k for k in args if k not in params]
    if unknown and drop_unknown:
        for k in unknown:
            del args[k]
        notes.append(f"ignored unknown argument(s) {', '.join(unknown)}; {tool} takes "
                     f"{', '.join(params)}")
    return args, notes


def default_why(tool: str, args: dict) -> str:
    """A visible reason for a call that forgot `why`, built from its own arguments."""
    bits = [f"{k}={args[k]!r}"[:40] for k in ("target", "text", "keys", "app", "window", "path",
                                              "direction") if k in args]
    return f"{tool} {' '.join(bits)}".strip()


# -- validation errors ----------------------------------------------------------------------
def usage(tool: str, schema: dict) -> str:
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    parts = []
    for name, prop in props.items():
        types = "|".join(sorted(t for t in _schema_types(prop) if t)) or "any"
        if "enum" in prop:
            types = "|".join(prop["enum"])
        parts.append(f"{name}{'' if name in required else '?'}: {types}")
    line = f"{tool}({', '.join(parts)})"
    if tool in EXAMPLES:
        line += f"\nexample: {EXAMPLES[tool]}"
    return line


def teach_validation_error(tool: str, errors: list[dict], schema: dict) -> str:
    """`bad_args:` text for a Pydantic ValidationError's `.errors()`."""
    props = schema.get("properties", {})
    problems = []
    for err in errors:
        loc = ".".join(str(p) for p in err.get("loc", ()) if p != "arguments") or "arguments"
        field = str(err.get("loc", ("",))[0])
        kind = err.get("type", "")
        if kind == "missing":
            doc = props.get(field, {}).get("description", "")
            problems.append(f"missing `{field}`" + (f" ({doc})" if doc else ""))
        else:
            got = err.get("input")
            got_s = json.dumps(got, ensure_ascii=False, default=str)[:60]
            problems.append(f"`{loc}` got {got_s}: {err.get('msg', kind)}")
    # Union types repeat one problem per branch; keep each once.
    seen: list[str] = []
    for p in problems:
        if p not in seen:
            seen.append(p)
    return (f"bad_args: {tool}: {'; '.join(seen[:4])}. Fix the call and retry.\n"
            f"usage: {usage(tool, schema)}")
