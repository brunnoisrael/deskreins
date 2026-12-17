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
_OCR_MAX_EDGE = 3200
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


_NAMEABLE = frozenset({"invoke", "toggle", "select", "expand", "value"})


def has_unnamed_controls(elements: list[Element]) -> bool:
    """True when a control the agent would act on has no accessible name (Tk's native buttons,
    owner-drawn controls): a text-only agent cannot tell those apart."""
    return any(not e.name.strip() and e.patterns & _NAMEABLE and e.role not in ("TitleBar", "Pane")
               for e in elements)


def name_from_text(elements: list[Element], words: list[Element]) -> list[Element]:
    """Give unnamed controls the on-screen text inside them (left to right, top to bottom).
    Returns the elements with those names filled, plus the words that fell inside no control
    (labels next to fields and checkboxes, as clickable OcrText elements)."""
    from dataclasses import replace

    used: set[int] = set()
    out: list[Element] = []
    for e in elements:
        if e.name.strip() or not (e.patterns & _NAMEABLE) or e.role in ("TitleBar", "Pane"):
            out.append(e)
            continue
        inside = [w for w in words
                  if e.rect[0] <= (w.rect[0] + w.rect[2]) // 2 <= e.rect[2]
                  and e.rect[1] <= (w.rect[1] + w.rect[3]) // 2 <= e.rect[3]]
        inside.sort(key=lambda w: ((w.rect[1] + w.rect[3]) // 20, w.rect[0]))
        used.update(id(w) for w in inside)
        name = " ".join(w.name for w in inside)[:80]
        out.append(replace(e, name=name) if name else e)
    covered = [e.rect for e in elements]
    loose = []
    for w in words:
        if id(w) in used:
            continue
        cx, cy = (w.rect[0] + w.rect[2]) // 2, (w.rect[1] + w.rect[3]) // 2
        if any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in covered
               if (r[2] - r[0]) * (r[3] - r[1]) < 200_000):  # inside a real control, not a pane
            continue
        loose.append(w)
    out.extend(_join_lines(loose))
    return out


def _join_lines(words: list[Element]) -> list[Element]:
    """Words next to each other on one line become one OcrText element ("Status: Ready")."""
    from dataclasses import replace

    phrases: list[Element] = []
    for w in sorted(words, key=lambda w: (w.rect[1], w.rect[0])):
        h = max(1, w.rect[3] - w.rect[1])
        for i, p in enumerate(phrases):
            ph = max(1, p.rect[3] - p.rect[1])
            same_line = abs((p.rect[1] + p.rect[3]) - (w.rect[1] + w.rect[3])) / 2 <= max(h, ph) / 2
            if same_line and 0 <= w.rect[0] - p.rect[2] <= 1.2 * max(h, ph):
                phrases[i] = replace(p, name=f"{p.name} {w.name}"[:80],
                                     rect=(p.rect[0], min(p.rect[1], w.rect[1]), w.rect[2],
                                           max(p.rect[3], w.rect[3])))
                break
        else:
            phrases.append(w)
    return phrases


def _run_windows_ocr(png_bytes: bytes, timeout_s: float = 4.0) -> list[OcrWord]:
    """Run Windows.Media.Ocr via PowerShell WinRT, piping base64 PNG via stdin (avoids 32 KB env limit)."""
    # Windows PowerShell 5.1 cannot await WinRT operations directly (no GetAwaiter on the COM
    # object): convert each IAsyncOperation to a .NET Task through AsTask, then wait on it.
    ps_script = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime;"
        "$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime];"
        "$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime];"
        "$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime];"
        "$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime];"
        "$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime];"
        "$at=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{"
        "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
        "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];"
        "function Wait-Op($op,$type){$t=$at.MakeGenericMethod($type).Invoke($null,@($op));"
        "$null=$t.Wait(-1);$t.Result};"
        "$b=[Convert]::FromBase64String(([Console]::In.ReadToEnd()).Trim());"
        "$ms=New-Object System.IO.MemoryStream(,$b);"
        "$ras=[System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms);"
        "$dec=Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) "
        "([Windows.Graphics.Imaging.BitmapDecoder]);"
        "$bmp=Wait-Op ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]);"
        "$eng=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
        "if(-not $eng){'[]';exit};"
        "$res=Wait-Op ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]);"
        "$out=@();"
        "foreach($line in $res.Lines){foreach($w in $line.Words){"
        "$r=$w.BoundingRect;"
        "$out+=@{text=$w.Text;l=[int]$r.X;t=[int]$r.Y;r=[int]($r.X+$r.Width);b=[int]($r.Y+$r.Height)}"
        "}};"
        "ConvertTo-Json -InputObject $out -Compress"
    )
    import base64

    b64 = base64.b64encode(png_bytes).decode("ascii")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            input=b64, capture_output=True, text=True, timeout=timeout_s,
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
    # The screenshot is downscaled; UI text at that size loses whole words (measured on a Tk
    # window: 2x recovered Confirm, Export, Continue and Username). Keep the input bounded.
    k = 2 if max(crop.size) * 2 <= _OCR_MAX_EDGE else 1
    if k > 1:
        crop = crop.resize((crop.width * k, crop.height * k), Image.LANCZOS)
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    words = _run_windows_ocr(buf.getvalue())[:max_words]
    out: list[Element] = []
    for idx, word in enumerate(words, start_id):
        wl_, wt_, wr_, wb_ = (v // k for v in word.rect)
        pl, pt = shot_map.to_physical(box[0] + wl_, box[1] + wt_)
        pr, pb = shot_map.to_physical(box[0] + wr_, box[1] + wb_)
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
