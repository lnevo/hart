from __future__ import annotations

import functools
import subprocess
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

import hartlib.root
from promo_shots import PromoError

ROOT = hartlib.root.REPO_ROOT
PHOTOS = ROOT / "media" / "photos-layout"
EVOLUTION = ROOT / "www" / "assets" / "behind" / "panel-evolution"
LOGO = ROOT / "www" / "assets" / "media" / "hart-logo.png"

FPS = 30


@dataclass(frozen=True)
class Format:
    """A video's frame: its size, and the stage box (x0, y0, x1, y1) that content sits in."""

    name: str
    w: int
    h: int
    stage: tuple[int, int, int, int]

    @property
    def land(self) -> bool:
        """16:9 for YouTube: captions in a left column, content on the right."""
        return self.name == "landscape"

    def centre(self) -> tuple[int, int]:
        return (self.stage[0] + self.stage[2]) // 2, (self.stage[1] + self.stage[3]) // 2


FORMATS: dict[str, Format] = {
    "vertical": Format("vertical", 1080, 1920, (0, 0, 1080, 1920)),  # TikTok, Reels, Shorts
    "landscape": Format("landscape", 1920, 1080, (720, 60, 1860, 1020)),  # YouTube
}
Frames = Callable[[int], Iterator[Image.Image]]  # n -> n RGB frames

BRAND = (11, 52, 62)  # dark teal of the site footer band
GOLD = (240, 192, 85)  # --accent-on-dark
WHITE = (255, 255, 255)
PHONE_CARD = {False: (900, 1500, 410), True: (560, 940, 70)}
CARD_AREA = (540, 1820)

# ---------------------------------------------------------------- fonts / text


class Fonts:
    def __init__(self, font_dir: Path | None) -> None:
        heavy = font_dir / "BarlowCondensed-ExtraBold.ttf" if font_dir else None
        semi = font_dir / "BarlowCondensed-SemiBold.ttf" if font_dir else None
        if heavy and heavy.exists() and semi and semi.exists():
            self.heavy, self.semi, self.index = str(heavy), str(semi), (0, 0)
        else:
            avenir = "/System/Library/Fonts/Avenir Next Condensed.ttc"
            self.heavy = self.semi = avenir
            self.index = (8, 4)  # Heavy, Demi Bold

    def get(self, size: int, heavy: bool = True) -> ImageFont.FreeTypeFont:
        path = self.heavy if heavy else self.semi
        return ImageFont.truetype(path, size, index=self.index[0 if heavy else 1])


def wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=font) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def caption_layer(fonts: Fonts, fmt: Format, text: str, kicker: str = "", y: int = 330) -> Image.Image:
    """Caption on a dark band, kept out of TikTok's top bar and bottom/right UI.

    Landscape puts it in a column left of the stage, centred top to bottom.
    """
    layer = Image.new("RGBA", (fmt.w, fmt.h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if fmt.land:
        font, kfont = fonts.get(84), fonts.get(40, heavy=False)
        lines = wrap(d, text.upper(), font, 560)
        line_h, pad, x0, x1 = 88, 40, 60, 680
        block_h = len(lines) * line_h + (60 if kicker else 0)
        top = (fmt.h - block_h) // 2
        d.rounded_rectangle((x0, top - pad, x1, top + block_h + pad - 6), radius=26, fill=(*BRAND, 228))
        cy = top
        if kicker:
            d.text((x0 + 40, cy), kicker.upper(), font=kfont, fill=GOLD)
            cy += 60
        for line in lines:
            d.text((x0 + 40, cy), line, font=font, fill=WHITE)
            cy += line_h
        return layer
    font = fonts.get(104)
    kfont = fonts.get(44, heavy=False)
    lines = wrap(d, text.upper(), font, 860)
    line_h = 108
    pad = 34
    block_h = len(lines) * line_h + (64 if kicker else 0)
    top = y
    box = (fmt.w // 2 - 470, top - pad, fmt.w // 2 + 470, top + block_h + pad - 6)
    d.rounded_rectangle(box, radius=26, fill=(*BRAND, 218))
    cy = top
    if kicker:
        d.text((fmt.w // 2, cy), kicker.upper(), font=kfont, fill=GOLD, anchor="mt")
        cy += 64
    for line in lines:
        d.text((fmt.w // 2, cy), line, font=font, fill=WHITE, anchor="mt")
        cy += line_h
    return layer


# ---------------------------------------------------------------- segments


@dataclass
class Segment:
    frames: Frames
    seconds: float
    caption: str = ""
    kicker: str = ""
    caption_y: int = 330

    @property
    def n(self) -> int:
        return round(self.seconds * FPS)


def cover(im: Image.Image, w: int, h: int, focus: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=focus)


def photo(
    fmt: Format,
    name: str,
    zoom: tuple[float, float] = (1.0, 1.1),
    focus: tuple[float, float] = (0.5, 0.5),
    drift: tuple[float, float] = (0.0, 0.0),
) -> Frames:
    """Slow push-in on one photo (Ken Burns), drawn from a 1.3x base."""

    def gen(n: int) -> Iterator[Image.Image]:
        src = ImageOps.exif_transpose(Image.open(PHOTOS / name)).convert("RGB")
        if fmt.land and src.height > src.width:
            yield from framed(src, n)
            return
        k = 1.3
        base = cover(src, int(fmt.w * k), int(fmt.h * k), focus)
        bw, bh = base.size
        for i in range(n):
            t = i / max(n - 1, 1)
            t = t * t * (3 - 2 * t)  # ease
            z = zoom[0] + (zoom[1] - zoom[0]) * t
            cw, ch = fmt.w * k / z, fmt.h * k / z
            cx = bw / 2 + drift[0] * fmt.w * t
            cy = bh / 2 + drift[1] * fmt.h * t
            box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
            yield base.resize((fmt.w, fmt.h), Image.BICUBIC, box=box)

    def framed(src: Image.Image, n: int) -> Iterator[Image.Image]:
        # Portrait photo in a 16:9 frame: sharp on the stage, blurred fill behind.
        blur = cover(src, fmt.w // 8, fmt.h // 8).filter(ImageFilter.GaussianBlur(4)).resize((fmt.w, fmt.h))
        blur = Image.blend(blur, Image.new("RGB", (fmt.w, fmt.h), BRAND), 0.45)
        ph = fmt.stage[3] - fmt.stage[1]
        pw = round(ph * src.width / src.height)
        sharp = src.resize((round(pw * 1.2), round(ph * 1.2)), Image.LANCZOS)
        cx, cy = fmt.centre()
        for i in range(n):
            t = i / max(n - 1, 1)
            t = t * t * (3 - 2 * t)
            z = zoom[0] + (zoom[1] - zoom[0]) * t
            cw, ch = sharp.width / z, sharp.height / z
            bx = (sharp.width - cw) / 2
            by = (sharp.height - ch) / 2
            im = sharp.resize((pw, ph), Image.BICUBIC, box=(bx, by, bx + cw, by + ch))
            frame = blur.copy()
            frame.paste(im, (cx - pw // 2, cy - ph // 2))
            yield frame

    return gen


def video_frames(
    path: Path, vf: str, size: tuple[int, int], start: float = 0.0, seconds: float | None = None
) -> Iterator[Image.Image]:
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start)]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-i", str(path), "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frame_bytes = size[0] * size[1] * 3
    assert proc.stdout
    while True:
        buf = proc.stdout.read(frame_bytes)
        if len(buf) < frame_bytes:
            break
        yield Image.frombytes("RGB", size, buf)
    if proc.wait():
        raise PromoError(f"ffmpeg could not decode {path}")


def schematic(fmt: Format) -> Frames:
    """The system schematic drawing itself, sped up to fit n frames."""
    return functools.partial(_schematic, fmt)


def _schematic(fmt: Format, n: int) -> Iterator[Image.Image]:
    src = EVOLUTION / "schematic-evolution.mp4"
    dur = float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)]
        ).strip()
    )
    speed = dur / (n / FPS)
    # Crop the frame border and fit the whole sheet to the phone width.
    fw, fh = (1140, 880) if fmt.land else (1040, 800)
    vf = f"setpts=PTS/{speed:.4f},fps={FPS},crop=1372:1058:14:11,scale={fw}:{fh}:flags=lanczos"
    frames = list(video_frames(src, vf, (fw, fh)))
    if not frames:
        raise PromoError(f"no frames from {src}")
    last = frames[-1]
    for i in range(n):
        im = frames[i] if i < len(frames) else last
        canvas = Image.new("RGB", (fmt.w, fmt.h), WHITE)
        if fmt.land:
            cx, cy = fmt.centre()
            canvas.paste(im, (cx - fw // 2, cy - fh // 2))
        else:
            canvas.paste(im, ((fmt.w - fw) // 2, 700))
        yield canvas


def ctc_pan(fmt: Format) -> Frames:
    """Pan across the USS CTC machine while its changes come in (the whole film, about 8 s)."""
    return functools.partial(_ctc_pan, fmt)


def _ctc_pan(fmt: Format, n: int) -> Iterator[Image.Image]:
    src = EVOLUTION / "uss-panel-evolution.mp4"
    ph = 800 if fmt.land else 1120
    pw = round(1200 * ph / 652)
    view = fmt.stage[2] - fmt.stage[0]
    vf = f"fps={FPS},crop=1200:652:0:62,scale={pw}:{ph}:flags=lanczos"
    frames = list(video_frames(src, vf, (pw, ph)))
    if not frames:
        raise PromoError(f"no frames from {src}")
    bg = (34, 34, 42)
    for i in range(n):
        t = i / max(n - 1, 1)
        t = t * t * (3 - 2 * t)
        im = frames[min(len(frames) - 1, int(i * len(frames) / n))]
        x = int((pw - view) * t)
        canvas = Image.new("RGB", (fmt.w, fmt.h), bg)
        top = (fmt.h - ph) // 2 if fmt.land else 620
        canvas.paste(im.crop((x, 0, x + view, ph)), (fmt.stage[0], top))
        yield canvas


def backdrop(fmt: Format, name: str | None) -> Image.Image:
    """Brand colour, or a layout photo blurred and tinted towards it (a copy)."""
    return _backdrop(name, fmt).copy()


@functools.lru_cache(maxsize=16)
def _backdrop(name: str | None, fmt: Format) -> Image.Image:
    if not name:
        return Image.new("RGB", (fmt.w, fmt.h), BRAND)
    src = ImageOps.exif_transpose(Image.open(PHOTOS / name)).convert("RGB")
    im = cover(src, fmt.w // 4, fmt.h // 4).filter(ImageFilter.GaussianBlur(6)).resize((fmt.w, fmt.h))
    return Image.blend(im, Image.new("RGB", (fmt.w, fmt.h), BRAND), 0.62)


class Scroll(NamedTuple):
    travel: int = 3300
    start: int = 0
    hold: float = 0.12


def phone_scroll(fmt: Format, shot: Path, scroll: Scroll = Scroll(), bg: str | None = None) -> Frames:
    """A page capture scrolling inside a rounded phone-sized card."""

    def gen(n: int) -> Iterator[Image.Image]:
        page = Image.open(shot).convert("RGB")
        sw, sh_, top_ = PHONE_CARD[fmt.land]
        cx = fmt.centre()[0]
        page = page.resize((sw, round(page.height * sw / page.width)), Image.LANCZOS)
        dist = max(0, min(page.height - sh_ - scroll.start, scroll.travel))
        mask = Image.new("L", (sw, sh_), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, sw, sh_), radius=48, fill=255)
        base = backdrop(fmt, bg)
        shadow = Image.new("RGBA", (fmt.w, fmt.h), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            (cx - sw // 2 - 6, top_ + 10, cx + sw // 2 + 6, top_ + sh_ + 18), radius=54, fill=(0, 0, 0, 150)
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(18))
        base.paste(shadow, (0, 0), shadow)
        wait = int(n * scroll.hold)
        for i in range(n):
            t = max(0.0, (i - wait) / max(n - 1 - wait, 1))
            t = t * t * (3 - 2 * t)
            y = scroll.start + int(dist * t)
            frame = base.copy()
            frame.paste(page.crop((0, y, sw, y + sh_)), (cx - sw // 2, top_), mask)
            yield frame

    return gen


def end_card(
    fonts: Fonts,
    fmt: Format,
    lines: Sequence[str] = ("Neville Island, Pittsburgh · HO scale", "Follow along as it gets built"),
) -> Frames:
    def gen(n: int) -> Iterator[Image.Image]:
        card = Image.new("RGB", (fmt.w, fmt.h), BRAND)
        logo = Image.open(LOGO).convert("RGBA")
        size, top, url_y, line_y = (420, 90, 560, 700) if fmt.land else (560, 420, 1060, 1200)
        logo = logo.resize((size, size), Image.LANCZOS)
        card.paste(logo, ((fmt.w - size) // 2, top), logo)
        d = ImageDraw.Draw(card)
        d.text((fmt.w // 2, url_y), "HARTRAILROAD.COM", font=fonts.get(118), fill=GOLD, anchor="mt")
        for k, line in enumerate(lines):
            d.text((fmt.w // 2, line_y + 75 * k), line, font=fonts.get(54, heavy=False), fill=WHITE, anchor="mt")
        for _ in range(n):
            yield card

    return gen
