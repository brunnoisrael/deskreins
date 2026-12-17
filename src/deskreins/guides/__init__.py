"""Per-app operating guides served by the `app_guide` tool.

Each guide is a markdown file in this folder with a small front matter (name, title, apps,
description) and `## ` sections that work as topics. They hold fast paths (one call that does
the work of several clicks), keyboard shortcuts and pitfalls. A tool, unlike an installed
skill, reaches every MCP client, and `observe` points at the guide of the app in front so a
model sees it exactly when it is useful.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

_DIR = Path(__file__).parent


@dataclass(frozen=True)
class Guide:
    name: str
    title: str
    description: str
    apps: tuple[str, ...]
    body: str
    sections: dict[str, str] = field(default_factory=dict)


def _parse(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    if text.startswith("---"):
        head, _, text = text[3:].partition("\n---")
        for line in head.strip().splitlines():
            key, sep, value = line.partition(":")
            if sep:
                meta[key.strip()] = value.strip()
    return meta, text.strip()


def _sections(body: str) -> dict[str, str]:
    out: dict[str, str] = {}
    current = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            out[current] = ""
        elif current is not None:
            out[current] += line + "\n"
    return {k: v.strip() for k, v in out.items()}


@cache
def all_guides() -> tuple[Guide, ...]:
    guides = []
    for path in sorted(_DIR.glob("*.md")):
        meta, body = _parse(path.read_text(encoding="utf-8"))
        apps = tuple(a.strip().lower() for a in meta.get("apps", "").split(",") if a.strip())
        guides.append(Guide(meta.get("name", path.stem), meta.get("title", path.stem),
                            meta.get("description", ""), apps, body, _sections(body)))
    return tuple(guides)


def find(app: str) -> Guide | None:
    """A guide by name ("excel"), title word, or exe ("excel.exe", "EXCEL")."""
    key = (app or "").strip().lower()
    if not key:
        return None
    exe = key if key.endswith(".exe") else key + ".exe"
    for g in all_guides():
        if key == g.name or exe in g.apps:
            return g
    for g in all_guides():
        if key in g.title.lower():
            return g
    return None


def for_exe(exe: str | None) -> Guide | None:
    """The guide for the app whose window is in front, if any. The shell guide is not
    announced for explorer.exe: the more specific explorer guide wins."""
    if not exe:
        return None
    low = exe.lower()
    for g in all_guides():
        if g.name != "windows" and low in g.apps:
            return g
    return None


def index() -> str:
    lines = ["app guides (call app_guide(app) for one, app_guide(app, topic) for one section):"]
    for g in all_guides():
        lines.append(f"- {g.name}: {g.title}. {g.description}")
    return "\n".join(lines)


def render(app: str | None, topic: str | None = None) -> str:
    if not app:
        return index()
    g = find(app)
    if g is None:
        names = ", ".join(x.name for x in all_guides())
        return (f"no guide for {app!r}; guides: {names}. Without a guide: observe, use the app's "
                "menus and standard keys (ctrl+s, ctrl+f, f12 Save As, alt for key tips).")
    if topic:
        t = topic.strip().lower()
        for name, text in g.sections.items():
            if t in name.lower():
                return f"# {g.title} - {name}\n{text}"
        return f"no topic {topic!r} in the {g.name} guide; topics: {', '.join(g.sections)}"
    return f"# {g.title}\n{g.body}"
