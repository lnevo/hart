from __future__ import annotations

import json
import re
from pathlib import Path

from portal_nojs_crew import esc
from portal_nojs_pages import _base, _read

PHOTOS_REL = Path("photos/index.html")
ROSTER_REL = Path("roster/index.html")

_ARCHIVE_ROOT = '<div id="archive-grid"><p class="muted">Loading…</p></div>'
_LAYOUT_ROOT = '<div class="gallery-masonry" id="layout-grid"><p class="muted">Loading…</p></div>'
_FLEET_ROOT = '<div class="fleet-view" id="fleet-view"><p class="muted">Loading…</p></div>'
_PHOTOS_NOTE = re.compile(r"<noscript><style>#archive-grid > p\.muted.*?</noscript>", re.S)
_ROSTER_NOTE = re.compile(r"<noscript><p class=\"small\">The device table needs JavaScript\..*?</noscript>", re.S)
_ROSTER_BODY = '<tbody id="roster-body"></tbody>'

PHOTOS_NOSCRIPT = (
    "<noscript><style>.photo-tabs, .archive-filters, .layout-controls, .fleet-controls, .archive-editbar"
    " { display: none; } .photo-cat[hidden] { display: block !important; }</style></noscript>"
)
ROSTER_NOSCRIPT = "<noscript><style>#roster-tools, #page-jump { display: none; }</style></noscript>"
SECTIONS = {"historical": "Historical", "layout": "Layout", "rolling-stock": "Rolling stock"}


def _size(it: dict) -> str:
    return f' width="{int(it["width"])}" height="{int(it["height"])}"' if it.get("width") and it.get("height") else ""


def _url(path: str | None, base: str) -> str:
    return path or "" if re.match(r"(https?:|data:)", path or "", re.I) else base + (path or "")


def _figure(it: dict, base: str, extra: list) -> str:
    src = _url(it.get("src"), base)
    thumb = _url(it.get("thumb") or it.get("src"), base)
    img = (
        f'<img src="{esc(thumb)}" alt="{esc(it.get("title"))}"{_size(it)} loading="lazy" decoding="async">'
    )
    if it.get("thumb") and it.get("thumb_webp"):
        # why: the same picture the JS gallery builds, the WebP copy first and the JPG img as the fallback
        img = f'<picture><source type="image/webp" srcset="{esc(_url(it["thumb_webp"], base))}">{img}</picture>'
    spans = "<br>".join(f"<span>{esc(s)}</span>" for s in extra if s)
    spans = f"<br>{spans}" if spans else ""
    return (
        f'<figure class="g-item"><a href="{esc(src)}">{img}</a><figcaption><strong>{esc(it.get("title"))}</strong>'
        f"{spans}</figcaption></figure>"
    )


def _group(heading: str, figures: list) -> str:
    return f'<h3>{esc(heading)}</h3><div class="gallery-masonry">{"".join(figures)}</div>' if figures else ""


def archive_html(data: dict, base: str) -> str:
    items = [it for it in data.get("items") or [] if it.get("bucket") == "curated"]
    out = ""
    for kind in data.get("kinds") or []:
        figs = [
            _figure(
                it,
                base,
                [" · ".join(x for x in (it.get("date"), kind.get("label")) if x), it.get("caption"), it.get("credit")],
            )
            for it in items
            if it.get("kind") == kind.get("id")
        ]
        out += _group(kind.get("label"), figs)
    return out


def albums_html(data: dict, base: str) -> str:
    out = ""
    for album in data.get("albums") or []:
        figs = [
            _figure(it, base, [it.get("caption")])
            for it in data.get("items") or []
            if it.get("album") == album.get("id")
        ]
        out += _group(album.get("label"), figs)
    return out


def render_photos(text: str, datas: dict, base: str = "../") -> str | None:
    if not all(root in text for root in (_ARCHIVE_ROOT, _LAYOUT_ROOT, _FLEET_ROOT)):
        return None
    new = text.replace(
        _ARCHIVE_ROOT, f'<div id="archive-grid" data-static>{archive_html(datas["archive"], base)}</div>', 1
    )
    new = new.replace(_LAYOUT_ROOT, f'<div id="layout-grid" data-static>{albums_html(datas["gallery"], base)}</div>', 1)
    new = new.replace(
        _FLEET_ROOT, f'<div class="fleet-view" id="fleet-view" data-static>{albums_html(datas["fleet"], base)}</div>', 1
    )
    for cat, label in SECTIONS.items():
        new = re.sub(
            rf'(<section class="photo-cat" id="cat-{cat}"[^>]*>)',
            lambda m: m.group(1) + f'<noscript><h2 class="section-title" id="{cat}">{label}</h2></noscript>',
            new,
            count=1,
        )
    return _PHOTOS_NOTE.sub(lambda _m: PHOTOS_NOSCRIPT, new, count=1)


def roster_row(item: dict) -> str:
    places = [p for p in (item.get("cp") or "").split(";") if p]
    return (
        f'<tr id="{esc(item.get("id"))}"><td><span class="kind-pill {esc(item.get("kind"))}">{esc(item.get("kind"))}'
        f'</span></td><td>{esc(item.get("publicName") or "")}</td><td class="mono">{esc(item.get("systemName") or "")}'
        f'</td><td>{esc(", ".join(places) or "—")}</td><td class="mono">{esc(item.get("hardware") or "—")}</td>'
        f'<td class="mono">{esc(item.get("mqtt") or "—")}</td><td>{esc(item.get("comment") or "")}</td></tr>'
    )


def render_roster(text: str, data: dict, base: str = "../") -> str | None:
    if _ROSTER_BODY not in text or 'id="roster-count"></span>' not in text:
        return None
    items = data.get("items") or []
    new = text.replace(
        _ROSTER_BODY, f'<tbody id="roster-body" data-static>{"".join(roster_row(i) for i in items)}</tbody>', 1
    )
    new = new.replace('id="roster-count"></span>', f'id="roster-count">{len(items)} shown</span>', 1)
    return _ROSTER_NOTE.sub(lambda _m: ROSTER_NOSCRIPT, new, count=1)


def add_pages(dest: Path) -> list[str]:
    done = []
    page = dest / PHOTOS_REL
    names = {"archive": "data/archive.json", "gallery": "data/gallery.json", "fleet": "data/fleet-gallery.json"}
    if page.is_file():
        try:
            datas = {k: _read(dest, rel) for k, rel in names.items()}
            text = page.read_text(encoding="utf-8")
            new = None if None in datas.values() else render_photos(text, datas, _base(text))
        except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
            print(f"WARNING: no static content for {PHOTOS_REL.as_posix()}: {e!r}")
        else:
            if new is None:
                print(
                    f"WARNING: no static content for {PHOTOS_REL.as_posix()}: a data file is missing or its empty markup moved"
                )
            else:
                page.write_text(new, encoding="utf-8")
                done.append(PHOTOS_REL.as_posix())
    page = dest / ROSTER_REL
    if page.is_file():
        try:
            data = _read(dest, "data/layout-index.json")
            text = page.read_text(encoding="utf-8")
            new = None if data is None else render_roster(text, data, _base(text))
        except (json.JSONDecodeError, OSError, KeyError, TypeError, ValueError) as e:
            print(f"WARNING: no static content for {ROSTER_REL.as_posix()}: {e!r}")
        else:
            if new is None:
                print(
                    f"WARNING: no static content for {ROSTER_REL.as_posix()}: data/layout-index.json is missing or its empty markup moved"
                )
            else:
                page.write_text(new, encoding="utf-8")
                done.append(ROSTER_REL.as_posix())
    return done
