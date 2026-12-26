"""Contrast from rendered pixels where axe-core cannot decide, rubric ux-2: archive/history/wiki/projects/kpi-v2.md."""

from __future__ import annotations

import base64
import json
import math
import re
import struct
import zlib
from collections.abc import Iterable
from typing import Any

import ux_timing

# why: a larger box is drawn at a smaller clip scale, which averages a smooth background and keeps the decode fast
MAX_PIXELS = 4096
PERCENTILE = 0.05
LARGE_PX = 24.0
LARGE_BOLD_PX = 18.66
COLOR = re.compile(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)")


class PngError(Exception):
    pass


def parse_color(text: str) -> tuple[float, float, float, float] | None:
    m = COLOR.fullmatch((text or "").strip())
    if not m:
        return None
    r, g, b = (float(m.group(i)) for i in (1, 2, 3))
    a = m.group(4)
    alpha = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
    return r, g, b, max(0.0, min(1.0, alpha))


def luminance(rgb: Iterable[float]) -> float:
    def lin(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: float, b: float) -> float:
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def large(size_px: float, weight: float) -> bool:
    # why: WCAG large text is 18 pt (24 px) or 14 pt (18.66 px) bold
    return size_px >= LARGE_PX or (size_px >= LARGE_BOLD_PX and weight >= 700)


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def decode_png(data: bytes) -> tuple[int, int, list[tuple[int, int, int]]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise PngError("not a PNG")
    pos, idat, head = 8, b"", None
    while pos + 8 <= len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if head is None:
        raise PngError("no IHDR")
    w, h, depth, ctype, _, _, interlace = head
    if depth != 8 or ctype not in (2, 6) or interlace:
        raise PngError(f"depth {depth}, colour type {ctype}, interlace {interlace}")
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    out: list[tuple[int, int, int]] = []
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 255
            elif f:
                raise PngError(f"filter {f}")
        for x in range(0, stride, bpp):
            r, g, b2 = line[x], line[x + 1], line[x + 2]
            if bpp == 4 and line[x + 3] < 255:
                k = line[x + 3] / 255
                r, g, b2 = (round(v * k + 255 * (1 - k)) for v in (r, g, b2))
            out.append((r, g, b2))
        prev = line
    return w, h, out


def judge(fg: tuple[float, float, float, float], pixels: list[tuple[int, int, int]]) -> float:
    r, g, b, alpha = fg
    ratios = []
    for p in pixels:
        text = (r * alpha + p[0] * (1 - alpha), g * alpha + p[1] * (1 - alpha), b * alpha + p[2] * (1 - alpha))
        ratios.append(ratio(luminance(text), luminance(p)))
    ratios.sort()
    return ratios[int(PERCENTILE * (len(ratios) - 1))]


def clip(box: dict[str, Any]) -> dict[str, float]:
    area = box["w"] * box["h"] * box.get("dpr", 1) ** 2
    scale = min(1.0, math.sqrt(MAX_PIXELS / area)) if area > 0 else 1.0
    return {"x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"], "scale": scale}


def flat_rgb(box: dict[str, Any]) -> tuple[int, int, int] | None:
    got = parse_color(box.get("flat") or "")
    return None if got is None else (round(got[0]), round(got[1]), round(got[2]))


def look(tab: Any, sel: str, known: dict[str, float]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    # why: a node with a known key is returned undrawn (shot None) and nothing on the page was hidden for it
    hidden = True
    try:
        with ux_timing.phase("contrast text box"):
            box = tab.eval(f"__ux.textBox({json.dumps(sel)}, {json.dumps(sorted(known))})")
        hidden = not box.get("known")
        if box.get("why") or not hidden:
            return box, None
        with ux_timing.phase("contrast screenshot"):
            shot = tab.send(
                "Page.captureScreenshot", {"format": "png", "clip": clip(box), "captureBeyondViewport": False}
            )
        return box, shot
    finally:
        if hidden:
            with ux_timing.phase("contrast show text"):
                tab.eval("__ux.showText()")


def verdict(box: dict[str, Any], shot: dict[str, Any]) -> tuple[float, list[tuple[int, int, int]]] | str:
    fg = parse_color(box["color"])
    if fg is None:
        return "colour not rgb"
    try:
        with ux_timing.phase("contrast decode"):
            pixels = decode_png(base64.b64decode(shot.get("data", "")))[2]
    except (PngError, zlib.error, ValueError, struct.error) as err:
        return f"screenshot: {err}"
    if not pixels:
        return "no pixels"
    with ux_timing.phase("contrast judge"):
        return round(judge(fg, pixels), 2), pixels


def sample(tab: Any, targets: list[Any], reuse: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {"judged": [], "undecided": {}}
    # why: a key's verdict (ux_probe.js flatBehind) is kept once a drawn node showed only that flat colour behind it
    known: dict[str, float] = {}
    for target in targets:
        got: tuple[float, list[tuple[int, int, int]]] | str = "in a frame or shadow root"
        box: dict[str, Any] = {}
        if isinstance(target, list) and len(target) == 1 and isinstance(target[0], str):
            box, shot = look(tab, target[0], known)
            got = (known[box["key"]], []) if box.get("known") else str(box.get("why") or "") or verdict(box, shot or {})
        if isinstance(got, str):
            out["undecided"][got] = out["undecided"].get(got, 0) + 1
            continue
        ratio_, pixels = got
        flat = flat_rgb(box)
        if reuse and pixels and box.get("key") and flat is not None and all(p == flat for p in pixels):
            known[box["key"]] = ratio_
        judged = {"target": target[0], "ratio": ratio_, "large": large(box["size"], box["weight"])}
        out["judged"].append({**judged, "color": box["color"]})
    return out


def fails(got: dict[str, Any], normal: float, big: float) -> list[dict[str, Any]]:
    return [
        {**j, "need": big if j["large"] else normal}
        for j in got.get("judged", [])
        if j["ratio"] + 1e-9 < (big if j["large"] else normal)
    ]
