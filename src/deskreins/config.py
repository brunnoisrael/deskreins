"""User configuration stored in the deskreins folder under APPDATA (config.toml)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

import tomli_w


@dataclass
class Config:
    allowed_apps: set[str] = field(default_factory=set)  # unused since v0.2: every app is allowed
    denied_apps: set[str] = field(default_factory=set)  # apps the agent must never touch
    confirm_password_typing: bool = True  # ask in the overlay before typing into a password field
    confirm_consequential: bool = False  # ask before clicking Send/Pay/Delete-like buttons
    semantic_after: bool = True  # after each action, diff the front window's UI tree too
    coordinate_guard: bool = True  # refuse a coordinate click if the screen there changed
    uia_click: bool = True  # left-click buttons/checkboxes through UI Automation, mouse as fallback
    uia_type: bool = True  # type into an empty text field through UI Automation, keyboard as fallback
    ocr_fallback: bool = True  # run OCR when UIA sees too few elements or a large blank Pane
    ocr_names: bool = True  # name controls UIA leaves unnamed from the text on them (Tk, owner-drawn)
    toast_guard: bool = True  # flag/refuse actions when an unexpected new window/toast appears
    datamark_text: bool = False  # spotlighting-style datamarking on untrusted UI/OCR text
    compact_observe: bool = True  # prune unnamed, pattern-less decorative elements
    delta_observe: bool = False  # opt-in MDL delta mode and image deduplication in observe
    stop_hotkey: str = "ctrl+alt+pause"
    bubble_corner: str = "bottom-right"
    bubble_opacity: float = 0.92
    max_image_edge: int = 1568
    vision: str = "on"  # "off": no screenshots in results, for text-only models
    tools: str = "all"  # "core": 11 tools instead of 18, for small models
    screenshot_to_file: bool = False
    log_level: str = "info"
    language: str = "auto"  # overlay text: auto (Windows display language), en, pt

    def __post_init__(self) -> None:
        self.allowed_apps = {a.lower() for a in self.allowed_apps}
        self.denied_apps = {a.lower() for a in self.denied_apps}


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / "deskreins"


def _default_path() -> Path:
    return config_dir() / "config.toml"


def load_config(path: Path | None = None) -> Config:
    p = path or _default_path()
    if not p.exists():
        return Config()
    with open(p, "rb") as f:
        raw = tomllib.load(f)
    known = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in raw.items() if k in known})


def save_config(cfg: Config, path: Path | None = None) -> None:
    p = path or _default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        f.name: (sorted(v) if isinstance(v := getattr(cfg, f.name), set) else v)
        for f in fields(Config)
    }
    with open(p, "wb") as f:
        tomli_w.dump(data, f)
