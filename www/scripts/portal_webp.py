"""WebP companions of the built site's pictures (the photo group, portal_photos.py)."""

from __future__ import annotations

import functools
import hashlib
import html
import io
import json
import os
import re
from pathlib import Path

from hartlib.core import fingerprint as fp

_WEBP_MIN_BYTES = 20_000  # JPEGs and PNGs over this get a WebP companion (a PNG's is lossless)
_IMG_TAG = re.compile(r"<img\b[^>]*>")
_IMG_SRC = re.compile(r"""(?<![\w-])src=(["'])([^"']+?\.(?:jpe?g|png))\1""", re.I)
_IMG_SKIP = re.compile(r"""(?<![\w-])(?:srcset|sizes|data-src)=""", re.I)
_IMG_WIDTHS = re.compile(r'\sdata-webp-widths="([\d, ]+)"')
_IMG_DATA_SIZES = re.compile(r'\sdata-sizes="([^"]*)"')
_WEBP_VARIANT_QUALITY = 72


def webp_bytes(im, **params) -> bytes:
    from portal_photos import _jpeg_cache

    cache = _jpeg_cache()
    if cache is None:
        buf = io.BytesIO()
        im.save(buf, "WEBP", **params)
        return buf.getvalue()
    import PIL
    from PIL import features

    h = hashlib.sha256(f"webp|{PIL.__version__}|{features.version('webp')}|{im.mode}|{im.size}|".encode())
    for name, value in sorted(params.items()):
        h.update(f"|{name}=".encode())
        h.update(value if isinstance(value, bytes) else repr(value).encode())
    h.update(im.tobytes())
    k = h.hexdigest() + ".webp"
    store = fp.Cache(cache)
    data = store.get(k)
    if data is None:
        buf = io.BytesIO()
        im.save(buf, "WEBP", **params)
        data = buf.getvalue()
        store.put(k, data)
    else:
        try:  # why: the last-use stamp feeds pruning, and a concurrent build may have pruned the file since the read
            os.utime(store.path(k))
        except OSError:
            pass
    return data


def save_webp(im, out: Path, **params) -> None:
    out.write_bytes(webp_bytes(im, **params))


# why: JOB 32 step 5. What a picture file yields (its size after the EXIF turn, its WebP, its WebP at a width) is a function of
# why: its bytes, so each is kept by the file's hash and the code of this file; the file is decoded only when one is not
# why: kept yet (decoding, turning and resizing every picture of every page was 2.3 of the 2.7 s a one-page edit cost).
class _Picture:
    def __init__(self, jpg: Path) -> None:
        self.jpg = jpg
        self.is_png = jpg.suffix.lower() == ".png"
        self._base = f"{_code_key()}|{hashlib.sha256(jpg.read_bytes()).hexdigest()}|{int(self.is_png)}"
        self._decoded = None

    def _kept(self, kind: str, make) -> bytes:
        from portal_photos import _jpeg_cache

        cache = _jpeg_cache()
        if cache is None:
            return make()
        store, k = fp.Cache(cache), hashlib.sha256(f"{self._base}|{kind}".encode()).hexdigest() + ".pic"
        data = store.get(k)
        if data is None:
            data = make()
            store.put(k, data)
        else:
            try:
                os.utime(store.path(k))
            except OSError:
                pass
        return data

    def _decode(self):
        from PIL import Image, ImageOps

        if self._decoded is None:
            with Image.open(self.jpg) as im:
                if self.is_png and (getattr(im, "is_animated", False) or im.mode.startswith("I")):
                    self._decoded = (None, {})
                else:
                    icc = im.info.get("icc_profile")
                    out = ImageOps.exif_transpose(im).convert(
                        "RGBA" if self.is_png and ("A" in im.getbands() or "transparency" in im.info) else "RGB"
                    )
                    self._decoded = (out, {"icc_profile": icc} if icc else {})
        return self._decoded

    def width(self) -> int:
        # why: the width after the EXIF turn, 0 for a picture that gets no WebP
        make = lambda: json.dumps(self._size()).encode()  # noqa: E731
        return json.loads(self._kept("size", make))["width"]

    def _size(self) -> dict:
        out = self._decode()[0]
        return {"width": out.width if out is not None else 0}

    def full(self) -> bytes:
        return self._kept("full", lambda: self._encode(None))

    def at(self, width: int) -> bytes:
        return self._kept(f"w{width}", lambda: self._encode(width))

    def _encode(self, width: int | None) -> bytes:
        from PIL import Image

        out, extra = self._decode()
        quality = {"lossless": True} if self.is_png else {"quality": _WEBP_VARIANT_QUALITY if width else 78}
        if width:
            out = out.resize((width, round(out.height * width / out.width)), Image.LANCZOS)
        return webp_bytes(out, method=6, **quality, **extra)


@functools.cache
def _code_key() -> str:
    import PIL
    from PIL import features

    h = hashlib.sha256(Path(__file__).read_bytes())
    h.update(f"|{PIL.__version__}|{features.version('webp')}".encode())
    return h.hexdigest()


def _responsive_picture(tag: str, ref: str, jpg: Path, widths: re.Match, made: dict) -> str:
    sizes = _IMG_DATA_SIZES.search(tag)
    plain = _IMG_DATA_SIZES.sub("", _IMG_WIDTHS.sub("", tag))
    webp = jpg.with_suffix(".webp")
    pic = _Picture(jpg)
    width = pic.width()
    if not width:  # why: an animated or 16-bit PNG gets no WebP
        return ""
    wanted = [w for w in sorted({int(n) for n in re.findall(r"\d+", widths.group(1))}) if w < width * 0.9]
    if not wanted or (webp.exists() and jpg not in made):
        return ""
    if jpg not in made:
        webp.write_bytes(pic.full())
    entries = []
    for w in wanted:
        name = jpg.with_name(f"{jpg.stem}-{w}.webp")
        if jpg not in made or not name.exists():  # why: another page may ask for a width this build has not made yet
            name.write_bytes(pic.at(w))
        entries.append(f"{html.escape(Path(ref).with_name(name.name).as_posix())} {w}w")
    entries.append(f"{html.escape(Path(ref).with_suffix('.webp').as_posix())} {width}w")
    made[jpg] = max(jpg.stat().st_size - webp.stat().st_size, 0)
    attr = f' sizes="{sizes.group(1)}"' if sizes else ""
    return f'<picture><source type="image/webp" srcset="{", ".join(entries)}"{attr}>{plain}</picture>'


_VIDEO_TAG = re.compile(r"<video\b[^>]*>")
_VIDEO_POSTER = re.compile(r"""(?<![\w-])poster=(["'])([^"']+?\.(?:jpe?g|png))\1""", re.I)


def _webp_poster(tag: str, page: Path, dest_root: Path, made: dict) -> str:
    # why: a <video poster> names one file, so it takes the picture's WebP companion (made here when no <img> got one)
    got = _VIDEO_POSTER.search(tag)
    if not got or re.match(r"[a-z][a-z0-9+.-]*:|//|[?#]", got.group(2), re.I):
        return tag
    ref = got.group(2)
    jpg = ((dest_root if ref.startswith("/") else page.parent) / ref.lstrip("/")).resolve()
    if dest_root.resolve() not in jpg.parents or not jpg.is_file() or jpg.stat().st_size < _WEBP_MIN_BYTES:
        return tag
    _plain_webp(jpg, made)
    if not made[jpg] or not jpg.with_suffix(".webp").is_file():
        return tag
    return tag.replace(
        got.group(0), f"poster={got.group(1)}{html.escape(Path(ref).with_suffix('.webp').as_posix())}{got.group(1)}"
    )


def _plain_webp(jpg: Path, made: dict[Path, int]) -> None:
    # why: made[jpg] is the bytes saved, 0 when WebP did not pay or an author's WebP already stands there
    if jpg in made:
        return
    webp = jpg.with_suffix(".webp")
    if webp.exists():  # a WebP already in the tree is the author's: never overwrite or delete it
        made[jpg] = 0
        return
    pic = _Picture(jpg)
    if not pic.width():  # why: an animated or 16-bit PNG gets no WebP
        made[jpg] = 0
        return
    webp.write_bytes(pic.full())
    gain = jpg.stat().st_size - webp.stat().st_size
    if gain < jpg.stat().st_size * 0.15:
        webp.unlink()
        gain = 0
    made[jpg] = gain


def _json_img_webp(node: object, dest_root: Path) -> bool:
    # why: the crew pages draw their pictures from data, so the data names the WebP of each "img" that got one
    changed = False
    if isinstance(node, dict):
        img = node.get("img")
        if isinstance(img, str) and img.lower().endswith((".png", ".jpg", ".jpeg")) and "://" not in img:
            webp = Path(img).with_suffix(".webp")
            if (dest_root / webp).is_file() and "img_webp" not in node:
                node["img_webp"] = webp.as_posix()
                changed = True
        for value in list(node.values()):
            changed = _json_img_webp(value, dest_root) or changed
    elif isinstance(node, list):
        for value in node:
            changed = _json_img_webp(value, dest_root) or changed
    return changed


def _webp_companions(dest_root: Path) -> int:
    # why: WebP beside each static <img> over 20 KB inside a <picture>, the original as fallback; raises PillowMissing without Pillow
    from portal_photos import _require_pillow

    _require_pillow("WebP companions")
    made: dict[Path, int] = {}  # JPEG -> bytes saved (0 when WebP did not pay)
    for page in sorted(dest_root.rglob("*.html")):
        text = page.read_text(encoding="utf-8")
        if "<img" not in text and "<video" not in text:
            continue

        def wrap(m: re.Match, page: Path = page, text: str = text) -> str:
            tag = m.group(0)
            src = _IMG_SRC.search(tag)
            if (
                not src
                or _IMG_SKIP.search(tag)
                or "<picture" in text[max(0, m.start() - 200) : m.start()].rsplit("</picture>", 1)[-1]
            ):
                return tag
            ref = src.group(2)
            if re.match(r"[a-z][a-z0-9+.-]*:|//|[?#]", ref, re.I) or "'" in ref or "+" in ref:
                return tag
            base = dest_root if ref.startswith("/") else page.parent
            jpg = (base / ref.lstrip("/")).resolve()
            if dest_root.resolve() not in jpg.parents or not jpg.is_file() or jpg.stat().st_size < _WEBP_MIN_BYTES:
                return tag
            widths = _IMG_WIDTHS.search(tag)
            if widths:
                got = _responsive_picture(tag, ref, jpg, widths, made)
                if got:
                    return got
                tag = _IMG_DATA_SIZES.sub("", _IMG_WIDTHS.sub("", tag))
            _plain_webp(jpg, made)
            if not made[jpg]:
                return tag
            return f'<picture><source srcset="{html.escape(Path(ref).with_suffix(".webp").as_posix())}" type="image/webp">{tag}</picture>'

        new = _IMG_TAG.sub(wrap, text)

        def poster(m: re.Match, page: Path = page) -> str:
            return _webp_poster(m.group(0), page, dest_root, made)

        new = _VIDEO_TAG.sub(poster, new)
        if new != text:
            page.write_text(new, encoding="utf-8")
    crew = dest_root / "data" / "crew.json"
    if crew.is_file():
        data = json.loads(crew.read_text(encoding="utf-8"))
        if _json_img_webp(data, dest_root):
            crew.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return sum(made.values())
