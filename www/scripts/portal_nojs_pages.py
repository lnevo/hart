"""Stage 7b, Prototype, the Layout Explorer and the Sitemap as plain HTML.

history/ carries what its own page script writes (the node run in portal_nojs_shared.draw).
layout/ gets its map from data/layout-index-cats.json (js/layout-explorer.js). The page scripts can redraw their content. A failed JSON load keeps the static copy instead of the error box.

Left out of the static copy: the Layout Explorer's controls that need JavaScript (the search, filters, zoom and the
clickable switch and mast dots). Without JavaScript it shows the whole board.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from portal_nojs_shared import esc, page_base, read_json

HISTORY_REL = Path("history/index.html")
LAYOUT_REL = Path("layout/index.html")
SITEMAP_REL = Path("sitemap/index.html")

_READING = re.compile(r'(<ul\b[^>]*\bid="reading-list"[^>]*>).*?(</ul>)', re.S)
_SITEMAP_ROOT = re.compile(
    r'<div class="folio sheet" id="sitemap-sections"><p class="muted">Loading…</p></div>\s*<noscript>.*?</noscript>',
    re.S,
)
_LAYOUT_NOTE = re.compile(r"<noscript><style>#layout-meta \{ display: none; \}</style>.*?</noscript>", re.S)
_LAYOUT_META = re.compile(r'<p class="intro" id="layout-meta">Loading layout map…</p>')

# Without JavaScript the Layout Explorer shows the whole board at the page's width with its controls hidden.
LAYOUT_NOSCRIPT = (
    "<noscript><style>.explorer-page .toolbar, .explorer-page .map-hint, #detail { display: none; }"
    " .map-scroll-explorer { aspect-ratio: auto; max-height: none; min-height: 0; }"
    " #map-zoom-wrap, #map-stage { display: block; width: 100%; } #map-stage #schematic { width: 100%; }</style>"
    '<p class="small">Without JavaScript the map does not zoom, and its switches and masts do not open. The'
    ' <a href="../crew/maps/schematic/system-schematic.pdf">system schematic (SM-01, PDF)</a> shows the whole layout'
    " with its switch numbers and masts.</p>"
)


def layout_summary(items: list, base: str) -> str:
    by: dict[str, dict[str, list[str]]] = {}
    for i in items:
        kind = "switch" if i.get("kind") == "turnout" else "mast"
        names = by.setdefault(i.get("cp") or "", {"switch": [], "mast": []})[kind]
        if i.get("publicName") not in names:
            names.append(i.get("publicName"))
    rows = "".join(
        f'<tr><th scope="row">{esc(cp or "No place")}</th><td>{len(v["switch"])}</td><td>{len(v["mast"])}</td></tr>'
        for cp, v in by.items()
    )
    return (
        '<h2>The map by place</h2><div class="table-wrap"><table class="data-table"><thead><tr>'
        '<th scope="col">Place</th><th scope="col">Switches</th><th scope="col">Masts</th></tr></thead>'
        f"<tbody>{rows}</tbody></table></div>"
        f'<p class="small">The <a href="{esc(base)}crew/maps/schematic/system-schematic.svg">system schematic (SM-01)</a>'
        f' and the <a href="{esc(base)}roster/index.html">Device viewer</a> list each switch and mast by number.</p>'
    )


# —— Prototype: what the page's own script writes ——


def _written(drawn: dict) -> tuple[dict, dict]:
    """(innerHTML by id, textContent by id) of a page the node run drew; ValueError with its script's errors."""
    if drawn["errors"]:
        raise ValueError("; ".join(drawn["errors"]))
    return drawn["html"], drawn["text"]


def render_history(text: str, drawn: dict) -> str | None:
    """The page keeps its committed reading list when articles.json names no library page."""
    if not _READING.search(text):
        return None
    rows = _written(drawn)[0].get("reading-list")
    return _READING.sub(lambda m: m.group(1) + rows + m.group(2), text, count=1) if rows else text


# —— Layout Explorer ——


def render_layout(text: str, data: dict, base: str = "../") -> str | None:
    """The meta line and the board picture layout-explorer.js load() draws; the dots and details need JavaScript."""
    if not _LAYOUT_META.search(text) or 'id="schematic"' not in text:
        return None
    c = data.get("counts") or {}
    meta = (
        f"Digicon Master · {c.get('mapped') or 0} devices · {c.get('turnout') or 0} switches · "
        f"{c.get('signal') or 0} masts · panel photos in Photos → Control panels"
    )
    new = _LAYOUT_META.sub(lambda _m: f'<p class="intro" id="layout-meta" data-static>{esc(meta)}</p>', text, count=1)
    image = data.get("image") or {}
    path = image.get("path") or "assets/layout/HART_cats_digicon.png"
    new = new.replace('<img id="schematic" ', f'<img id="schematic" src="{esc(base + path)}" ', 1)
    if image.get("width") and image.get("height"):
        new = new.replace(
            '<div class="map-scroll map-scroll-explorer" id="map-scroll">',
            '<div class="map-scroll map-scroll-explorer" id="map-scroll" style="aspect-ratio: '
            f'{image["width"]} / {image["height"]}">',
            1,
        )
    note = LAYOUT_NOSCRIPT + layout_summary(data.get("items") or [], base) + "</noscript>"
    return _LAYOUT_NOTE.sub(lambda _m: note, new, count=1)


def sitemap_groups(site: dict, index: dict) -> list[dict]:
    skip = SITEMAP_REL.as_posix()
    pages = [r for r in index.get("records", []) if r.get("kind") in ("page", "article") and r["url"] != skip]
    nav = site.get("nav") or []
    groups = [{"label": n["label"], "hub": n["href"], "items": []} for n in nav]
    groups.append({"label": "More pages", "hub": "", "items": []})
    by_url: dict[str, int] = {}
    for r in pages:
        if not r.get("page"):
            continue
        for i, n in enumerate(nav):
            if r["page"] in (n.get("pages") or [n.get("id")]):
                by_url[r["url"]] = i
                break
    for r in pages:
        at = by_url.get(r["url"])
        parts = r["url"].split("/")[:-1]
        while at is None and parts:
            at = by_url.get("/".join(parts) + "/index.html")
            parts.pop()
        groups[len(nav) if at is None else at]["items"].append(r)
    for g in groups:
        g["items"].sort(key=lambda r: (r["url"] != g["hub"], r["title"].lower()))
    return [g for g in groups if g["items"]]


def render_sitemap(text: str, site: dict, index: dict, base: str = "../") -> str | None:
    if not _SITEMAP_ROOT.search(text):
        return None
    sections, links = [], []
    for n, g in enumerate(sitemap_groups(site, index)):
        ident, label = f"sitemap-{n}", esc(g["label"])
        links.append(f'<li><a href="#{ident}">{label}</a></li>')
        items = "".join(
            ('<li class="is-hub">' if r["url"] == g["hub"] else "<li>")
            + f'<a href="{esc(base + r["url"])}">{esc(r["title"])}</a></li>'
            for r in g["items"]
        )
        sections.append(
            f'<section class="site-group"><h2 id="{ident}">{label}</h2><ul class="sitemap-list">{items}</ul></section>'
        )
    block = f'<div class="folio sheet" id="sitemap-sections" data-static>{"".join(sections)}</div>'
    new = _SITEMAP_ROOT.sub(lambda _m: block, text, count=1)
    return new.replace(
        '<nav class="jump" id="page-jump" aria-label="On this page" hidden></nav>',
        '<nav class="jump" id="page-jump" aria-label="On this page">'
        f'<p class="jump-label">On this page</p><ul>{"".join(links)}</ul></nav>',
        1,
    )


def add_sitemap(dest: Path) -> bool:
    page = dest / SITEMAP_REL
    site, index = read_json(dest, "data/site.json"), read_json(dest, "search-index.json")
    if not page.is_file() or site is None or index is None:
        return False
    text = page.read_text(encoding="utf-8")
    new = render_sitemap(text, site, index, page_base(text))
    if new is None:
        print("WARNING: no static content for sitemap/index.html: its Loading line has moved")
        return False
    page.write_text(new, encoding="utf-8")
    return True


def add_pages(dest: Path, drawn: dict[str, dict]) -> list[str]:
    """Fill each built page whose data file is there; the pages filled. A page whose markup has moved away from
    what this stage looks for gets a WARNING naming it."""
    jobs = [
        (HISTORY_REL, "data/articles.json", lambda text, *_: render_history(text, drawn[HISTORY_REL.as_posix()])),
        (LAYOUT_REL, "data/layout-index-cats.json", render_layout),
    ]
    done = []
    for rel, data_rel, render in jobs:
        page = dest / rel
        if not page.is_file():
            continue
        try:
            data = read_json(dest, data_rel)
        except (json.JSONDecodeError, OSError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: {data_rel} cannot be read ({e})")
            continue
        text = page.read_text(encoding="utf-8")
        try:
            new = render(text, data, page_base(text)) if data is not None else None
        except (KeyError, TypeError, IndexError, ValueError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: {data_rel} has no {e!r}")
            continue
        if new is None:
            print(
                f"WARNING: no static content for {rel.as_posix()}: "
                + (f"{data_rel} is missing" if data is None else "its empty content markup has moved")
            )
            continue
        page.write_text(new, encoding="utf-8")
        done.append(rel.as_posix())
    return done
