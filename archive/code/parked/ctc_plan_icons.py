"""gen_ctc_track_plan.py's icon GIFs, preview and profile copy; docs/parked/UNPARK.md"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from ctc_plan_xml import U


RAIL = (255, 255, 255, 255)
PTS_N = (255, 214, 80, 255)
PTS_R = (255, 170, 40, 255)


def _save_gif(im, path: Path) -> None:
    """1-bit transparency GIF (index 0 = empty)."""
    from PIL import Image

    w, h = im.size
    rgba = im.convert("RGBA")
    pal = Image.new("P", (w, h))
    pal.putpalette([0, 0, 0, 255, 255, 255, 255, 214, 80, 255, 170, 40, 255, 40, 40] + [0, 0, 0] * 251)
    data = []
    for y in range(h):
        for x in range(w):
            r, g, b, a = rgba.getpixel((x, y))
            if a < 128:
                data.append(0)
            elif r > 200 and g > 200 and b > 200:
                data.append(1)
            elif r > 200 and g < 80:
                data.append(4)
            elif g > 180:
                data.append(2)
            else:
                data.append(3)
    pal.putdata(data)
    pal.save(path, transparency=0, disposal=2)


def _bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    pts = []
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x0 += sx
        if e2 < dx:
            err += dx
            y0 += sy
    return pts


def _punch_black(im):
    im = im.convert("RGBA")
    pix = im.load()
    for y in range(im.size[1]):
        for x in range(im.size[0]):
            r, g, b, a = pix[x, y]
            if r < 40 and g < 40 and b < 40:
                pix[x, y] = (0, 0, 0, 0)
    return im


def write_cell_icons(thin_dir: Path, jmri_res: Path, cell_w: int) -> None:
    from PIL import Image, ImageDraw

    thin_dir.mkdir(parents=True, exist_ok=True)
    n = cell_w
    mid = n // 2
    last = n - 1
    bar = 6

    def blank():
        return Image.new("RGBA", (n, n), (0, 0, 0, 0))

    def stroke(im, x0, y0, x1, y1, color=RAIL, width=bar):
        pix = im.load()
        w, h = im.size
        dx, dy = x1 - x0, y1 - y0
        if abs(dx) >= abs(dy):
            half = width // 2
            offsets = [(0, oy) for oy in range(-half, half + 1)]
        else:
            half = width // 2
            offsets = [(ox, 0) for ox in range(-half, half + 1)]
        for x, y in _bresenham(x0, y0, x1, y1):
            for ox, oy in offsets:
                xx, yy = x + ox, y + oy
                if 0 <= xx < w and 0 <= yy < h:
                    pix[xx, yy] = color

    us = blank()
    stroke(us, 0, mid, mid, 0)
    _save_gif(us, thin_dir / "cell-us.gif")
    ls = blank()
    stroke(ls, mid, last, last, mid)
    _save_gif(ls, thin_dir / "cell-ls.gif")
    ub = blank()
    stroke(ub, mid, 0, last, mid)
    _save_gif(ub, thin_dir / "cell-ub.gif")
    lb = blank()
    stroke(lb, 0, mid, mid, last)
    _save_gif(lb, thin_dir / "cell-lb.gif")

    block = jmri_res / "icons/USS/track/block"
    if (block / "line025.gif").is_file():
        h = _punch_black(Image.open(block / "line025.gif"))
        _save_gif(h, thin_dir / "stock-h.gif")
        _save_gif(h.rotate(90, expand=True), thin_dir / "stock-v.gif")
    if (block / "eotwht.gif").is_file():
        _save_gif(_punch_black(Image.open(block / "eotwht.gif")), thin_dir / "stock-end.gif")
    if not (thin_dir / "stock-h.gif").is_file():
        h = Image.new("RGBA", (24, 8), (0, 0, 0, 0))
        ImageDraw.Draw(h).rectangle((0, 1, 23, 6), fill=RAIL)
        _save_gif(h, thin_dir / "stock-h.gif")
        _save_gif(h.rotate(90, expand=True), thin_dir / "stock-v.gif")
    if not (thin_dir / "stock-end.gif").is_file():
        end = Image.new("RGBA", (26, 16), (0, 0, 0, 0))
        ImageDraw.Draw(end).rectangle((0, 4, 19, 11), fill=RAIL)
        ImageDraw.Draw(end).rectangle((19, 0, 25, 15), fill=RAIL)
        _save_gif(end, thin_dir / "stock-end.gif")

    def dot(color):
        im = Image.new("RGBA", (9, 9), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((1, 1, 7, 7), fill=color)
        return im

    _save_gif(dot(PTS_N), thin_dir / "pts-closed.gif")
    _save_gif(dot(PTS_R), thin_dir / "pts-thrown.gif")
    _save_gif(dot(PTS_N), thin_dir / "pts-unknown.gif")
    _save_gif(dot((180, 180, 180, 255)), thin_dir / "pts-inconsistent.gif")


def render_preview(gui_text: str, out: Path, resolve: Callable[[str], Path | None], panel_w: int) -> None:
    from PIL import Image, ImageDraw, ImageFont

    W, H = panel_w, 560
    S = 2
    img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 22)
        font_sm = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 14)
    except OSError:
        font = font_sm = ImageFont.load_default()

    def paste(path: Path, x: int, y: int, rot: int = 0) -> None:
        if not path.exists():
            return
        tile = Image.open(path).convert("RGBA")
        if rot:
            tile = tile.rotate(-90 * rot, expand=True)
        tile = tile.resize((tile.size[0] * S, tile.size[1] * S), Image.Resampling.NEAREST)
        img.alpha_composite(tile, (x * S, y * S))

    for m in re.finditer(
        r'<positionablelabel x="(\d+)" y="(\d+)"[^>]*>\s*<icon url="([^"]+)"[^>]*>(?:\s*<rotation>(\d+)</rotation>)?',
        gui_text,
    ):
        x, y, url, rot = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4) or 0)
        if y > H:
            continue
        p = resolve(url)
        if p:
            paste(p, x, y, rot)

    for m in re.finditer(
        r'<turnouticon turnout="([^"]+)" x="(\d+)" y="(\d+)"[^>]*>.*?<closed url="([^"]+)"',
        gui_text,
        re.S,
    ):
        x, y, url = int(m.group(2)), int(m.group(3)), m.group(4)
        if y > H:
            continue
        p = resolve(url)
        if p:
            paste(p, x, y)

    for m in re.finditer(
        r'<sensoricon sensor="([^"]+)" x="(\d+)" y="(\d+)"',
        gui_text,
    ):
        x, y = int(m.group(2)), int(m.group(3))
        if y > H:
            continue
        sensor = m.group(1)
        if sensor.endswith(":LEVER"):
            p = resolve(U + "plate/levers/lever-left-wide.gif")
        elif sensor.endswith(":CB"):
            p = resolve(U + "plate/levers/code.gif")
        else:
            p = resolve(U + "sensor/red-off.gif")
        if p:
            paste(p, x, y)

    for m in re.finditer(
        r'<positionablelabel x="(\d+)" y="(\d+)"[^>]*text="([^"]+)"[^>]*size="(\d+)"[^>]*red="(\d+)" green="(\d+)" blue="(\d+)"',
        gui_text,
    ):
        x, y, text, size = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4))
        rgb = (int(m.group(5)), int(m.group(6)), int(m.group(7)))
        if y > H:
            continue
        draw.text((x * S, y * S), text, fill=rgb + (255,), font=font if size >= 12 else font_sm)

    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out)
    print("preview %s (%dx%d)" % (out, W * S, H * S))


def install_preference_icons(thin_dir: Path, gui_xml: Path) -> list[Path]:
    """Copy preference:ctc/icons GIFs (and GUIObjects.xml) into local profiles."""
    dests: list[Path] = []
    candidates = [
        Path.home() / "JMRI_UserFiles",
    ]
    for base in candidates:
        if not base.is_dir():
            continue
        if base.name == "JMRI_UserFiles":
            dests.append(base / "ctc")
        dests.extend(p / "ctc" for p in base.glob("*.jmri") if p.is_dir())
    written: list[Path] = []
    gifs = sorted(thin_dir.glob("*.gif"))
    if not gifs:
        return written
    for dest in dests:
        icons = dest / "icons"
        icons.mkdir(parents=True, exist_ok=True)
        for gif in gifs:
            target = icons / gif.name
            target.write_bytes(gif.read_bytes())
            written.append(target)
        if gui_xml.is_file():
            panel = dest / "GUIObjects.xml"
            panel.write_bytes(gui_xml.read_bytes())
            written.append(panel)
        print("CTC icons -> %s" % dest)
    return written
