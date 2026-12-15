from __future__ import annotations

import inspect
import io
import os
import sys
from pathlib import Path

THUMB_WEBP_QUALITY = 74
THUMB_WEBP_MIN_GAIN = 0.15


def fingerprint():
    """hartlib.core.fingerprint, found by walking up to tools/hartlib/src (hartlib needs git, so it is loaded late)."""
    src = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()]
    if not src:
        sys.exit(f"no tools/hartlib/src above {__file__}")
    if src[0] not in sys.path:
        sys.path.insert(0, src[0])
    from hartlib.core import fingerprint as fp

    return fp


def _render(jpg: Path, out) -> None:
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
        fp = fingerprint()
        store = fp.Cache(cache)
        k = fp.key(f"{_SOURCE}|{THUMB_WEBP_QUALITY}|", key, jpg) + ".webp"
        data = store.get(k)
        if data is None:
            buf = io.BytesIO()
            _render(jpg, buf)
            data = buf.getvalue()
            store.put(k, data)
        else:
            os.utime(store.path(k))  # last use, for pruning
        webp.write_bytes(data)
    if webp.stat().st_size > jpg.stat().st_size * (1 - THUMB_WEBP_MIN_GAIN):
        webp.unlink()
        return False
    return True
