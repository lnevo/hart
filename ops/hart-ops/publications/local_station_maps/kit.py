"""Palette, fonts and drawing primitives (rails, dots, labels, switch pills, colour chips) of the
whole-railroad station map, rebuild_station_map_full.py.

pub_fonts sits beside this package in publications/. Importing kit puts that folder on sys.path
and refuses a pub_fonts loaded from another checkout.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import ImageDraw, ImageFont

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

PUB = REPO_ROOT / "ops/hart-ops/publications"
use("ops/hart-ops/publications")

import pub_fonts  # noqa: E402

if Path(pub_fonts.__file__).resolve().parent != PUB:
    raise ImportError(
        f"pub_fonts was loaded from {pub_fonts.__file__}, not from {PUB}; another checkout is earlier on sys.path"
    )

Point = tuple[float, float]
RGB = tuple[int, int, int]

# TT-23 palette (match SM-01)
BG = (255, 255, 255)
INK = (0x16, 0x16, 0x16)
SW_FILL = (0x0F, 0x47, 0x61)

ARIAL_BOLD = pub_fonts.ARIAL_BOLD
GEORGIA = pub_fonts.GEORGIA
GEORGIA_BOLD = pub_fonts.GEORGIA_BOLD


def _font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """The font at ``path``; a missing font falls back to the PIL default with a warning naming it."""
    try:
        return ImageFont.truetype(path, size)
    except OSError as exc:
        print(f"station map: cannot load font {path} ({exc}); using the PIL default font", file=sys.stderr)
        return ImageFont.load_default()


def _line(draw: ImageDraw.ImageDraw, a: Point, b: Point, *, w: float = 4, fill: RGB = INK) -> None:
    """Thick rail as a constant-width polygon (no end caps — junctions use dots)."""
    x0, y0 = float(a[0]), float(a[1])
    x1, y1 = float(b[0]), float(b[1])
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return
    px = -dy / length * (w / 2)
    py = dx / length * (w / 2)
    draw.polygon(
        [
            (x0 + px, y0 + py),
            (x1 + px, y1 + py),
            (x1 - px, y1 - py),
            (x0 - px, y0 - py),
        ],
        fill=fill,
    )


def _dot(draw: ImageDraw.ImageDraw, p: Point, *, r: float = 7, fill: RGB = INK) -> None:
    x, y = p
    draw.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline=fill)


def _label(
    draw: ImageDraw.ImageDraw, p: Point, text: str, font: ImageFont.FreeTypeFont, *, anchor: str = "mm", fill: RGB = INK
) -> None:
    draw.text(p, text, font=font, fill=fill, anchor=anchor)


def _sw_badge(draw: ImageDraw.ImageDraw, p: Point, text: str, font: ImageFont.FreeTypeFont) -> None:
    """Small switch-number pill on the diagram."""
    x, y = p
    tw = draw.textlength(text, font=font)
    pad_x, pad_y = 7, 3
    w, h = tw + pad_x * 2, font.size + pad_y * 2
    box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
    draw.rounded_rectangle(box, radius=8, fill=SW_FILL)
    draw.text((x, y), text, font=font, fill=(255, 255, 255), anchor="mm")


def _color_chip(draw: ImageDraw.ImageDraw, p: Point, fill_hex: str, *, size: float = 14) -> None:
    x, y = p
    r = size / 2
    rgb = tuple(int(fill_hex[i : i + 2], 16) for i in (0, 2, 4))
    draw.rectangle([x - r, y - r, x + r, y + r], fill=rgb, outline=INK, width=1)
