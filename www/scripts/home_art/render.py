#!/usr/bin/env hart-python
"""Draw the home page's still pictures: scripts/home_art/*.svg to assets/home/*.webp, and the steam puff.

The banner on ai/index.html is the home page's bridge scene held still, in sepia, with the bridge and train taken
from index.html.

The drawings hold thousands of shapes, slow for a browser to redraw while the page scrolls, so the page gets images.
Run it after editing a drawing: hart-python www/scripts/home_art/render.py (needs Google Chrome).
"""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
SITE = HERE.parents[1]
OUT = SITE / "assets/home"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# drawing: its viewBox, and the image widths
PICTURES = {
    "island": ((1600, 500), (1200, 2400)),
    "helix": ((900, 680), (800, 1600)),
    "signal": ((1600, 960), (1200, 2400)),
    "bridge-light": ((1600, 520), (2000,)),
    "bridge-dark": ((1600, 520), (2000,)),
}
SKY = ("#e7edef", "#cfdad8")  # the banner's sky, top and foot: the layer's own in css/home.css
# the sepia of the photograph on operators/index.html, by brightness
SEPIA = (
    (0, 30, 74, 108, 143, 175, 212, 255),
    (
        (39, 25, 8),
        (58, 45, 29),
        (94, 78, 54),
        (123, 107, 81),
        (158, 142, 115),
        (190, 174, 147),
        (225, 211, 185),
        (241, 228, 202),
    ),
)
BANNER_HEAD = 735  # where the engine's nose stands on the bridge, left end 0, right end 842


def banner_train(svg: str) -> str:
    """Move the train to BANNER_HEAD, by the same perspective as positionTrain() in js/home.js."""
    grade = 7 / 842
    vanishing = 398 - (132 + grade * 398 - 64) / (grade + 32 / 338)
    unit = (625 - vanishing) / 0.55
    spots: list[str] = []
    offset, front = 0, float(BANNER_HEAD)
    for length in (307, 226, 226, 226, 226):
        offset += length
        rear = vanishing + (BANNER_HEAD - vanishing) * math.exp(-offset / unit)
        at, scale = (front if length == 307 else rear), (front - rear) / length
        spots.insert(0, f"matrix({scale:.5f} {grade * scale:.5f} 0 {scale:.5f} {at:.2f} {132 + grade * at:.2f})")
        front = rear
    start = svg.index('<g id="br-train">')
    places = iter(spots)
    # The cars and the engine are the five parts at the start of a line with a matrix of their own.
    moved, count = re.subn(
        r"(?m)^(<(?:use|g) [^>]*?)matrix\([^)]*\)", lambda m: m[1] + next(places), svg[start:], count=5
    )
    if count != 5:
        raise SystemExit("index.html: the bridge train no longer has five cars")
    return svg[:start] + moved


def banner() -> None:
    page = (SITE / "index.html").read_text(encoding="utf-8")
    start = page.index('<svg class="br-land"')
    bridge = banner_train(page[start : page.index("</svg>", start) + 6])
    back = (HERE / "bridge-light.svg").read_text(encoding="utf-8")
    # In one color the train would sink into the bridge, so it is lightened.
    css = f"body{{height:520px;background:linear-gradient({SKY[0]},{SKY[1]} 58%)}}svg{{position:absolute;inset:0}}#br-train{{filter:brightness(1.3)}}"
    gray = ImageOps.autocontrast(shoot(f"<style>{css}</style>{back}{bridge}", 1600, 520, 2000).convert("L"), cutoff=0.5)
    levels, tones = SEPIA
    toned = np.dstack([np.interp(np.asarray(gray), levels, band) for band in zip(*tones, strict=True)])
    Image.fromarray(toned.round().astype("uint8"), "RGB").save(OUT / "banner-sepia-2000.webp", quality=80, method=6)


def draw(name: str) -> None:
    (w, h), widths = PICTURES[name]
    full = shoot((HERE / f"{name}.svg").read_text(encoding="utf-8"), w, h, max(widths))
    for width in widths:
        size = (width, round(width * h / w))
        full.resize(size, Image.LANCZOS).save(OUT / f"{name}-{width}.webp", quality=80, method=6)


def shoot(svg: str, w: int, h: int, width: int) -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = Path(tmp) / "page.html", Path(tmp) / "shot.png"
        page.write_text(
            f"<!doctype html><style>*{{margin:0}}svg{{display:block;width:{w}px;height:{h}px}}</style>{svg}",
            encoding="utf-8",
        )
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000"]
        cmd += [
            f"--force-device-scale-factor={width / w}",
            f"--window-size={w},{h}",
            f"--user-data-dir={tmp}/chrome",
        ]
        subprocess.run([*cmd, f"--screenshot={shot}", page.as_uri()], check=True, capture_output=True, timeout=60)
        return Image.open(shot).convert("RGBA")


def steam(size: int = 256) -> None:
    rng = np.random.default_rng(3)
    noise = np.zeros((size, size))
    for cells, weight in ((4, 1.0), (8, 0.6), (16, 0.35), (32, 0.18)):
        grid = Image.fromarray(rng.random((cells, cells)).astype("float32"))
        noise += weight * np.asarray(grid.resize((size, size), Image.BICUBIC))
    noise = (noise - noise.min()) / (noise.max() - noise.min())
    y, x = np.mgrid[-1 : 1 : size * 1j, -1 : 1 : size * 1j]
    body = np.clip((1.05 - np.hypot(x, y)) * 1.9 - (1 - noise) * 0.9, 0, 1)
    alpha = body * body * (3 - 2 * body)
    tone = np.clip(165 + 65 * noise, 0, 255)
    rgba = np.dstack([tone, tone + 4, tone + 5, alpha * 190]).clip(0, 255).astype("uint8")
    Image.fromarray(rgba, "RGBA").save(OUT / "steam.webp", quality=75, method=6)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    steam()
    with ThreadPoolExecutor() as pool:
        list(pool.map(draw, PICTURES))
        pool.submit(banner).result()
