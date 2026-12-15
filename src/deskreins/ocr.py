"""OCR fallback restricted to UI Automation gaps (canvas, LibreOffice, custom-drawn UIs).

Uses Windows.Media.Ocr when available and converts recognized words into clickable
synthetic Element instances (`role="OcrText"`, `patterns={"ocr"}`) so they share
the same [id] targeting and annotation pipeline as UIA elements.
"""
from __future__ import annotations

import io
import json
import logging
import subprocess
from dataclasses import dataclass

from PIL import Image

from .capture import ScreenMap
from .uia import Element
from .windows import Rect, WindowInfo

log = logging.getLogger(__name__)

_MIN_UIA_ELEMENTS = 5
_LARGE_CONTAINER_RATIO = 0.40
_OCR_KNOWN_APPS = frozenset({"soffice.bin", "gimp-2.10.exe", "blender.exe", "figma.exe"})


@dataclass(frozen=True)
class OcrWord:
    text: str
    rect: Rect  # image-space (l, t, r, b)


def needs_ocr(elements: list[Element], window: WindowInfo | None) -> bool:
    """True when UIA likely missed interactive content (sparse tree or large Pane/Custom)."""
    if window is None:
        return False
    if window.exe.lower() in _OCR_KNOWN_APPS:
        return True
    if len(elements) < _MIN_UIA_ELEMENTS:
        return True
    wl, wt, wr, wb = window.rect
    win_area = max(1, (wr - wl) * (wb - wt))
    for e in elements:
        if e.role in ("Pane", "Custom", "Document") and not e.name.strip():
            el, et, er, eb = e.rect
            if ((er - el) * (eb - et)) / win_area >= _LARGE_CONTAINER_RATIO:
                return True
    return False


def _run_windows_ocr(png_bytes: bytes, timeout_s: float = 4.0) -> list[OcrWord]:
    """Run Windows.Media.Ocr via PowerShell WinRT without external Python dependencies."""
    ps_script = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime];"
        "$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime];"
        "$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime];"
        "$b=[Convert]::FromBase64String($env:DESKREINS_OCR_B64);"
        "$ms=New-Object System.IO.MemoryStream(,$b);"
        "$ras=[System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms);"
        "$dec=[Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras).GetAwaiter().GetResult();"
        "$bmp=$dec.GetSoftwareBitmapAsync().GetAwaiter().GetResult();"
        "$eng=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
        "if(-not $eng){'[]';exit};"
        "$res=$eng.RecognizeAsync($bmp).GetAwaiter().GetResult();"
        "$out=@();"
        "foreach($line in $res.Lines){foreach($w in $line.Words){"
        "$r=$w.BoundingRect;"
        "$out+=@{text=$w.Text;l=[int]$r.X;t=[int]$r.Y;r=[int]($r.X+$r.Width);b=[int]($r.Y+$r.Height)}"
        "}};"
        "ConvertTo-Json -InputObject $out -Compress"
    )
    import base64
    import os

    env = {**os.environ, "DESKREINS_OCR_B64": base64.b64encode(png_bytes).decode("ascii")}
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True, text=True, timeout=timeout_s, env=env,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        raw = json.loads(proc.stdout)
        if isinstance(raw, dict):
            raw = [raw]
        return [OcrWord(w["text"], (w["l"], w["t"], w["r"], w["b"]))
                for w in raw if w.get("text", "").strip()]
    except Exception:
        log.debug("Windows.Media.Ocr failed", exc_info=True)
        return []


def ocr_elements(
    image: Image.Image,
    shot_map: ScreenMap,
    window: WindowInfo,
    start_id: int,
    max_words: int = 80,
) -> list[Element]:
    """Run OCR on the window crop and return clickable OcrText Elements in physical coords."""
    import ctypes

    if not window.hwnd or not ctypes.windll.user32.IsWindow(window.hwnd):
        return []
    wl, wt, wr, wb = window.rect
    ix0, iy0 = shot_map.to_image(wl, wt)
    ix1, iy1 = shot_map.to_image(wr, wb)
    w, h = image.size
    box = (max(0, ix0), max(0, iy0), min(w, ix1), min(h, iy1))
    if box[2] - box[0] < 16 or box[3] - box[1] < 16:
        return []
    crop = image.crop(box)
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    words = _run_windows_ocr(buf.getvalue())[:max_words]
    out: list[Element] = []
    for idx, word in enumerate(words, start_id):
        pl, pt = shot_map.to_physical(box[0] + word.rect[0], box[1] + word.rect[1])
        pr, pb = shot_map.to_physical(box[0] + word.rect[2], box[1] + word.rect[3])
        if pr <= pl or pb <= pt:
            continue
        out.append(Element(
            id=idx,
            name=word.text,
            role="OcrText",
            rect=(pl, pt, pr, pb),
            patterns=frozenset({"ocr"}),
            is_password=False,
            enabled=True,
            hwnd=window.hwnd,
        ))
    return out
