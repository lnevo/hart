#!/usr/bin/env python3
"""Write the web sizes of the photos on behind/layout-docs.html and ai/clinic.html.

The full-size originals are in the gitignored media/site-page-photos/ (same folders as under assets/:
behind/layout-docs/photos/ and ai/clinic/); only the main checkout has media/, and HART_MEDIA names another one. This writes the
copies the pages show into www/assets/, each no bigger than its largest displayed size at 2x, and never enlarges:

  * layout-docs photos: the page shows a photo at most 34rem wide and 28rem (448 px) tall, so 1088 x 896 px.
  * clinic photos: each slide is drawn at 1920 x 1080 and scaled to its frame, so a photo is its box on the slide
    times 1.15 (a frame is at most about 1100 px wide, which is 2x a 0.57 scale; a full-screen 1080p show is 1x).
    The photo is cropped to its box (object-fit: cover), so the copy covers the box rather than fitting inside it.

    python3 www/scripts/resize_page_photos.py            # write the copies
    python3 www/scripts/resize_page_photos.py --check    # exit 1 if a copy is missing or not at its target size

Needs Pillow and media/; without media/ it says so and exits 0. --check compares sizes only: a byte-exact check
is not attempted, since another Pillow or libjpeg build encodes the same pixels to other bytes. To change a photo,
replace its original in media/site-page-photos/ and run this.
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT  # noqa: E402

WWW = REPO_ROOT / "www"
MEDIA = Path(os.environ.get("HART_MEDIA") or WWW.parent / "media")
ORIGINALS = MEDIA / "site-page-photos"
QUALITY = 80

LAYOUT_DOCS = "behind/layout-docs/photos"
LAYOUT_DOCS_FIT = (1088, 896)           # width, height of the largest display at 2x

CLINIC = "ai/clinic"
CLINIC_SCALE = 1.15
# A photo's box on the 1920 x 1080 slide (width, height); the image covers it.
COVER_BOX = (920, 1080)     # cover slide, right-hand panel
STORY_BOX = (980, 824)      # story slide; the wide layout's column is the largest
FIXTURE_BOX = (460, 330)    # four-up row of printed fixtures
COVER_PHOTOS = ("staging.jpg",)
STORY_PHOTOS = ("helix.jpg", "card-bins.jpg")


def clinic_box(name: str) -> tuple[int, int]:
    return COVER_BOX if name in COVER_PHOTOS else STORY_BOX if name in STORY_PHOTOS else FIXTURE_BOX


def target(rel: str, size: tuple[int, int]) -> tuple[int, int]:
    """The size the copy of photo rel (a path under assets/) is written at."""
    w, h = size
    folder, name = rel.rsplit("/", 1)
    if folder == LAYOUT_DOCS:
        box_w, box_h = LAYOUT_DOCS_FIT
        scale = min(box_w / w, box_h / h, 1.0)
    else:
        box_w, box_h = (round(v * CLINIC_SCALE) for v in clinic_box(name))
        scale = min(max(box_w / w, box_h / h), 1.0)
    return round(w * scale), round(h * scale)


def render(src: Path, rel: str) -> bytes:
    from PIL import Image, ImageOps   # here, so the size arithmetic above runs without Pillow
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im = im.resize(target(rel, im.size), Image.LANCZOS) if target(rel, im.size) != im.size else im
        out = io.BytesIO()
        im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def jobs() -> list[tuple[Path, str]]:
    found = []
    for folder in (LAYOUT_DOCS, CLINIC):
        for src in sorted((ORIGINALS / folder).glob("*.jpg")):
            found.append((src, f"{folder}/{src.name}"))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if a copy is missing or stale")
    args = ap.parse_args()
    if not ORIGINALS.is_dir():
        print(f"skipped: no originals at {ORIGINALS} (media/ is only in the main checkout; HART_MEDIA names another)")
        return 0
    try:
        from PIL import Image
    except ImportError:
        print("skipped: Pillow is not installed")
        return 0
    stale = 0
    for src, rel in jobs():
        dest = WWW / "assets" / rel
        if args.check:
            with Image.open(src) as im:
                want = target(rel, im.size)
            if not dest.is_file():
                have = None
            else:
                with Image.open(dest) as d:
                    have = d.size
            if have != want:
                print(f"stale: {dest.relative_to(WWW)} is {have}, wants {want}")
                stale += 1
            continue
        data = render(src, rel)
        dest.write_bytes(data)
        print(f"{rel}: {src.stat().st_size // 1024} KB -> {len(data) // 1024} KB")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
