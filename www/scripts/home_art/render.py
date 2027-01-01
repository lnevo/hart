#!/usr/bin/env hart-python
"""Draw the home page's still pictures: scripts/home_art/*.svg to assets/home/*.webp, and the steam puff.

The drawings hold thousands of shapes, slow for a browser to redraw while the page scrolls, so the page gets images.
Run it after editing a drawing: hart-python www/scripts/home_art/render.py (needs Google Chrome).
"""

from __future__ import annotations

import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "assets/home"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
# drawing: its viewBox, and the image widths
PICTURES = {
    "island": ((1600, 500), (1200, 2400)),
    "helix": ((900, 680), (800, 1600)),
    "signal": ((1600, 960), (1200, 2400)),
    "bridge-light": ((1600, 520), (2000,)),
    "bridge-dark": ((1600, 520), (2000,)),
}


def draw(name: str) -> None:
    (w, h), widths = PICTURES[name]
    with tempfile.TemporaryDirectory() as tmp:
        page, shot = Path(tmp) / "page.html", Path(tmp) / "shot.png"
        svg = (HERE / f"{name}.svg").read_text(encoding="utf-8")
        page.write_text(
            f"<style>*{{margin:0}}svg{{display:block;width:{w}px;height:{h}px}}</style>{svg}", encoding="utf-8"
        )
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000"]
        cmd += [
            f"--force-device-scale-factor={max(widths) / w}",
            f"--window-size={w},{h}",
            f"--user-data-dir={tmp}/chrome",
        ]
        subprocess.run([*cmd, f"--screenshot={shot}", page.as_uri()], check=True, capture_output=True, timeout=60)
        full = Image.open(shot).convert("RGBA")
    for width in widths:
        size = (width, round(width * h / w))
        full.resize(size, Image.LANCZOS).save(OUT / f"{name}-{width}.webp", quality=80, method=6)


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
