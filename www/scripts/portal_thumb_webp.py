from __future__ import annotations

import hashlib
import inspect
import os
import shutil
from pathlib import Path

THUMB_WEBP_QUALITY = 74
THUMB_WEBP_MIN_GAIN = 0.15


def _render(jpg: Path, out: Path) -> None:
    from PIL import Image, ImageOps

    with Image.open(jpg) as im:
        icc = im.info.get("icc_profile")
        ImageOps.exif_transpose(im).convert("RGB").save(
            out, "WEBP", quality=THUMB_WEBP_QUALITY, method=6, **({"icc_profile": icc} if icc else {})
        )


_SOURCE = inspect.getsource(_render)


def make(jpg: Path, cache: Path | None, key: bytes) -> bool:
    webp = jpg.with_suffix(".webp")
    if cache is None:
        _render(jpg, webp)
    else:
        h = hashlib.sha256(f"{_SOURCE}|{THUMB_WEBP_QUALITY}|".encode() + key + b"|")
        h.update(jpg.read_bytes())
        kept = cache / f"{h.hexdigest()}.webp"
        try:
            shutil.copyfile(kept, webp)
            os.utime(kept)
        except FileNotFoundError:
            tmp = kept.with_name(f"{kept.stem}.{os.getpid()}.tmp")
            try:
                _render(jpg, tmp)
                os.replace(tmp, kept)
            finally:
                tmp.unlink(missing_ok=True)
            shutil.copyfile(kept, webp)
    if webp.stat().st_size > jpg.stat().st_size * (1 - THUMB_WEBP_MIN_GAIN):
        webp.unlink()
        return False
    return True
