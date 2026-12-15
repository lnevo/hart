from __future__ import annotations

import inspect
import io
import os
from pathlib import Path

import portal_common  # noqa: F401
from hartlib.core import fingerprint as fp

THUMB_WEBP_QUALITY = 74
THUMB_WEBP_MIN_GAIN = 0.15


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
