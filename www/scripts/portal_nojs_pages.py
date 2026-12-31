"""Stage 7b, About, Prototype, Articles, lineage charts and the Layout Explorer as plain HTML.

about/ draws its sections from data/about.json, history/ and articles/ their links from data/articles.json, plants/ and railroads/
their charts from data/plants-lineage.json and data/chartiers-lineage.json, and layout/ its map from
data/layout-index-cats.json (js/layout-explorer.js). The lineage script filters the built chart in place.
Other page scripts can redraw their content. A failed JSON load keeps the static copy instead of the error box.

Left out of the static copy: the controls that need JavaScript (the year picker, the tabs and the line filter on the
lineage charts; on the Layout Explorer the search, filters, zoom and the clickable switch and mast dots). Without
JavaScript a lineage chart shows its year-by-year table under the lanes, and the Layout Explorer shows the whole board.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from portal_nojs_crew import _NAV_SRC, esc

ABOUT_REL = Path("about/index.html")
HISTORY_REL = Path("history/index.html")
ARTICLES_REL = Path("articles/index.html")
LAYOUT_REL = Path("layout/index.html")
SITEMAP_REL = Path("sitemap/index.html")
# Lineage pages and the data for their chart and table.
LINEAGE = {
    Path("plants/index.html"): "data/plants-lineage.json",
    Path("railroads/index.html"): "data/chartiers-lineage.json",
}

_ABOUT_ROOT = re.compile(r'<div id="about-sections"><p class="muted">Loading…</p></div>')
_READING = re.compile(r'(<ul\b[^>]*\bid="reading-list"[^>]*>).*?(</ul>)', re.S)
_ART_ROOT = re.compile(r'<div class="catalog-grid" id="art-grid"><p class="muted">Loading…</p></div>')
_ART_NOTE = re.compile(r"\s*<noscript><style>#art-grid > p\.muted \{ display: none; \}</style>.*?</noscript>", re.S)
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


def _read(dest: Path, rel: str):
    p = dest / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _set_text(text: str, el_id: str, value: str) -> str:
    """Fill an element's text by id (the page's textContent = …), when the tag holds no markup."""
    pat = re.compile(r'(<(\w+)\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*>)[^<]*(</\2>)')
    return pat.sub(lambda m: m.group(1) + esc(value) + m.group(3), text, count=1)


# —— About ——


def _about_id(heading: object) -> str:
    return "about-" + re.sub(r"[^a-z0-9]+", "-", str(heading or "").lower()).strip("-")


def about_section(s: dict, base: str, destinations: set[str]) -> str:
    """about/index.html's section(s)."""
    out = (
        f'<section class="panel"><h2 id="{_about_id(s.get("heading"))}">{esc(s.get("heading"))}</h2><div class="prose">'
    )
    out += "".join(f"<p>{esc(p)}</p>" for p in s.get("paragraphs") or [])
    img = s.get("image")
    if img:
        out += (
            f'<figure class="about-figure"><img src="{esc(base + img["src"])}" alt="{esc(img.get("alt") or "")}"'
            ' loading="lazy">'
            + (f"<figcaption>{esc(img['caption'])}</figcaption>" if img.get("caption") else "")
            + "</figure>"
        )
    if s.get("bullets"):
        out += "<ul>" + "".join(f"<li>{esc(b)}</li>" for b in s["bullets"]) + "</ul>"
    links = []
    for link in s.get("links") or []:
        if link["href"] not in destinations:
            destinations.add(link["href"])
            links.append(f'<a href="{esc(base + link["href"])}">{esc(link["label"])}</a>')
    if links:
        out += '<p class="about-links muted">See also: ' + " · ".join(links) + "</p>"
    return out + "</div></section>"


def render_about(text: str, data: dict, base: str = "../") -> str | None:
    if not _ABOUT_ROOT.search(text):
        return None
    destinations = {m["href"] for m in data.get("more") or []}
    body = "".join(about_section(s, base, destinations) for s in data.get("sections") or [])
    new = _ABOUT_ROOT.sub(lambda _m: f'<div id="about-sections" data-static>{body}</div>', text, count=1)
    new = _set_text(new, "about-title", data.get("title") or "About HART")
    new = _set_text(new, "about-lede", data.get("lede") or "")
    new = _set_text(new, "more-title", data.get("more_title") or "")
    more = "".join(
        f'<a class="card" href="{esc(base + m["href"])}"><h3>{esc(m.get("label"))}</h3><p>{esc(m.get("blurb"))}</p></a>'
        for m in data.get("more") or []
    )
    new = new.replace(
        '<div class="card-grid" id="more-grid"></div>', f'<div class="card-grid" id="more-grid">{more}</div>', 1
    )
    heads = [(_about_id(s.get("heading")), s.get("heading")) for s in data.get("sections") or []]
    if data.get("more_title"):
        heads.append(("more-title", data["more_title"]))
    if not heads:
        return new
    arrow = '<svg class="forward" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12h18m-8-8 8 8-8 8"/></svg>'
    links = "".join(f'<li><a href="#{i}">{esc(h)}{arrow}</a></li>' for i, h in heads)
    return new.replace(
        '<nav class="contents" id="page-jump" aria-label="On this page" hidden></nav>',
        f'<nav class="contents" id="page-jump" aria-label="On this page"><p class="jump-label">On this page</p><ul>{links}</ul></nav>',
        1,
    )


# —— Prototype and Articles ——


def render_history(text: str, data: dict, base: str = "../") -> str | None:
    if not _READING.search(text):
        return None
    rows = []
    for item in data.get("items") or []:
        href = item.get("href") or ""
        if not href.startswith("library/"):
            continue
        kind = f'<span class="eyebrow">{esc(item["kind"])}</span>' if item.get("kind") else ""
        blurb = f'<span class="detail">{esc(item["blurb"])}</span>' if item.get("blurb") else ""
        rows.append(
            f'<li><a class="entry" href="{esc(base + href)}"><span>{kind}'
            f"<strong>{esc(item.get('title'))}</strong>{blurb}</span></a></li>"
        )
    if not rows:
        return text
    return _READING.sub(lambda m: m.group(1) + "".join(rows) + m.group(2), text, count=1)


def render_articles(text: str, data: dict, base: str = "../") -> str | None:
    if not _ART_ROOT.search(text):
        return None
    groups: dict[str, list[dict]] = {}
    for item in data.get("items") or []:
        groups.setdefault(_kind_id(item.get("kind") or ""), []).append(item)
    cards, kinds, seen = [], [], set()
    for a in (item for group in groups.values() for item in group):
        kind = a.get("kind") or ""
        slug = _kind_id(kind)
        ident = ""
        if slug != "kind-" and slug not in seen:
            seen.add(slug)
            kinds.append(kind)
            ident = slug
        attr = f' id="{ident}"' if ident else ""
        title = esc(a.get("title"))
        cards.append(
            f'<article class="catalog-card"{attr}><p class="kind">{esc(kind)}</p><h2 id="{_art_id(a.get("title"))}">{title}'
            f'</h2><p>{esc(a.get("blurb"))}</p><div class="actions"><a class="btn" href="{esc(base + a["href"])}"'
            f' aria-label="Read {title}">Read</a></div></article>'
        )
    new = _ART_ROOT.sub(
        lambda _m: f'<div class="catalog-grid" id="art-grid" data-static>{"".join(cards)}</div>', text, count=1
    )
    new = _set_text(new, "art-title", data.get("title") or "Articles")
    new = _set_text(new, "art-lede", data.get("lede") or "")
    if kinds:
        links = "".join(f'<li><a href="#{_kind_id(k)}">{esc(k)}</a></li>' for k in kinds)
        new = new.replace(
            '<nav class="jump" id="page-jump" aria-label="On this page" hidden></nav>',
            '<nav class="jump" id="page-jump" aria-label="On this page">'
            f'<p class="jump-label">On this page</p><ul>{links}</ul></nav>',
            1,
        )
    return _ART_NOTE.sub("", new, count=1)


def _art_id(title: object) -> str:
    return "art-" + re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")


def _kind_id(kind: str) -> str:
    return "kind-" + re.sub(r"[^a-z0-9]+", "-", kind.lower()).strip("-")


# —— Lineage charts (js/lineage.js) ——


class Lineage:
    def __init__(self, data: dict, base: str):
        self.d = data
        self.base = base

    def card(self, c: dict) -> str:
        name = c["name"]
        wordmark = c.get("wordmark") or name
        name_mark = not c.get("logo") and wordmark == name
        logo_cls = 'class="lin-logo name-mark" aria-hidden="true"' if name_mark else 'class="lin-logo"'
        if c.get("logo"):
            size = f' width="{esc(c["logo_w"])}" height="{esc(c["logo_h"])}"' if c.get("logo_w") else ""
            logo = f'<img src="{esc(self.base + c["logo"])}" alt="{esc(name)} logo"{size} loading="lazy">'
            if c.get("logo_webp"):
                logo = f'<picture><source srcset="{esc(self.base + c["logo_webp"])}" type="image/webp">{logo}</picture>'
        else:
            logo = f'<span class="wordmark">{esc(wordmark)}</span>'
        maybe = f' data-maybe="{esc(c["maybe"][0])}-{esc(c["maybe"][1])}"' if c.get("maybe") else ""
        frm = "" if c.get("from") is None else c["from"]
        to = 9999 if c.get("to") is None else c["to"]
        change = f' data-change="{esc(c["change"])}"' if c.get("change") else ""
        heading = '<h3 class="sr-only">' if name_mark else "<h3>"
        under = '<p class="under">Under PC&amp;C</p>' if c.get("pcc") else ""
        note = f'<p class="note">{esc(c["note"])}</p>' if c.get("note") else ""
        return (
            f'<article class="lin-card" data-from="{esc(frm)}" data-to="{esc(to)}"{maybe}{change}>'
            f"<div {logo_cls}>{logo}</div>"
            f'<div class="lin-body">{heading}{esc(name)}</h3><p class="yrs">{esc(c.get("years"))}</p></div>'
            f'<div class="details">{under}<p class="made">{esc(c.get("made"))}</p>{note}</div>'
            "</article>"
        )

    def steps(self, items: list) -> str:
        parts = []
        for step in items:
            if step.get("handoff"):
                parts.append(f'<li class="handoff">{esc(step["handoff"])}</li>')
            else:
                parts.append(f'<li class="company">{self.card(step)}</li>')
        return "".join(parts)

    @staticmethod
    def end_box(end: dict | None) -> str:
        if not end:
            return ""
        is_open = end.get("state") == "open"
        change = f' data-change="{esc(end["change"])}"' if end.get("change") else ""
        return (
            f'<li class="handoff">Today</li><li class="terminus"><div class="lane-end{" is-open" if is_open else ""}">'
            f'<b>{"Still here" if is_open else "Ended"}</b><span class="end-note"{change}>{esc(end.get("text"))}</span></div></li>'
        )

    def lane(self, lane: dict, merges: bool) -> str:
        if lane.get("hart"):
            link = (
                f'<a href="{esc(self.base + (lane.get("hartHref") or "briefing/index.html#industries"))}">'
                f"On HART: {esc(lane['hart'])}</a>"
            )
        elif lane.get("link"):
            link = f'<a href="{esc(self.base + lane["link"]["href"])}">{esc(lane["link"]["label"])}</a>'
        else:
            link = ""
        lid = esc(lane["id"])
        color = f' style="--lane:{esc(lane["color"])}"' if lane.get("color") else ""
        tail = '<a class="lane-tail" href="#merge">Continue to the join ↓</a>' if merges else ""
        return (
            f'<section class="lane{" merges" if merges else ""}" data-lane="{lid}" aria-labelledby="lane-{lid}"{color}>'
            f'<div class="lane-head"><h2 id="lane-{lid}" tabindex="-1">{esc(lane["title"])}</h2>{link}{tail}</div>'
            f'<ol class="lane-steps">{self.steps(lane["steps"])}{self.end_box(lane.get("end"))}</ol>'
            "</section>"
        )

    def merge_block(self, merge: dict, inputs: list[dict]) -> str:
        title = " + ".join(lane["title"] for lane in inputs)
        return (
            '<section class="merge" id="merge" aria-labelledby="merge-lines merge-label" tabindex="-1">'
            f'<div class="lane-head"><h2 id="merge-lines">{esc(title)}</h2>'
            f'<p id="merge-label">{esc(merge["label"])}</p></div>'
            f'<ol class="lane-steps">{self.steps(merge["steps"])}{self.end_box(merge.get("end"))}</ol></section>'
        )

    def groups(self) -> list[dict]:
        lanes = list(self.d["lanes"])
        merge = self.d.get("merge")
        if merge:
            last = max(i for i, lane in enumerate(lanes) if lane["id"] in merge["lanes"])
            lanes.insert(last + 1, merge)
        return lanes

    def lanes(self) -> str:
        merge = self.d.get("merge")
        inputs = [lane for lane in self.d["lanes"] if merge and lane["id"] in merge["lanes"]]
        return "".join(
            self.merge_block(merge, inputs) if lane is merge else self.lane(lane, lane in inputs)
            for lane in self.groups()
        )

    def railroad_table(self, first: int, last: int) -> dict:
        """Group consecutive years with the same chart marks, including overlaps and possible operators."""
        groups = self.groups()
        merge = self.d["merge"]
        companies = [[s for s in group["steps"] if "name" in s] for group in groups]
        rows = []
        for year in range(first, last + 1):
            cells = []
            for group in companies:
                names = []
                for c in group:
                    start, end = c.get("from"), c.get("to")
                    if start is not None and start <= year and (end is None or year <= end):
                        label = c["name"]
                        if c is merge["steps"][-1] and c.get("note"):
                            label += f" ({c['note']})"
                        names.append(label)
                    elif c.get("maybe") and c["maybe"][0] <= year <= c["maybe"][1]:
                        names.append(c["name"] + " ?")
                cells.append(" / ".join(names) or "—")
            if rows and rows[-1]["cells"] == cells:
                rows[-1]["to"] = year
                rows[-1]["years"] = f"{rows[-1]['from']}–{year}"
            else:
                rows.append({"from": year, "to": year, "years": str(year), "cells": cells})
        return {
            "headers": [group["label"] if group is merge else group["title"] for group in groups],
            "separator": groups.index(merge),
            "rows": rows,
            "note": (
                "Each row groups years with the same chart marks. A dash means no mark. "
                "A question mark means the railroad may have run it that year."
            ),
        }

    @staticmethod
    def table(t: dict) -> str:
        heads = ["Years"] + list(t.get("headers") or [])
        sep = -1 if t.get("separator") is None else t["separator"]
        body, prev = [], None
        for r in t.get("rows") or []:
            cells = "".join(
                f'<td class="{"same" if prev and prev[i] == cell else ""}{" sep" if i == sep else ""}">{esc(cell)}</td>'
                for i, cell in enumerate(r["cells"])
            )
            prev = r["cells"]
            body.append(
                f'<tr data-from="{r["from"]}" data-to="{r["to"]}"><th scope="row">{esc(r["years"])}</th>{cells}</tr>'
            )
        sep_cls = ' class="sep"'
        return (
            "<thead><tr>"
            + "".join(f'<th scope="col"{sep_cls if i == sep + 1 else ""}>{esc(h)}</th>' for i, h in enumerate(heads))
            + "</tr></thead><tbody>"
            + "".join(body)
            + "</tbody>"
        )


def render_lineage(text: str, data: dict, base: str = "../") -> str | None:
    """A built lineage page with its chart filled in, or None when the page no longer has the empty chart."""
    root = '<div class="lanes" id="lanes"></div>'
    if root not in text:
        return None
    lin = Lineage(data, base)
    new = _set_text(text, "lin-title", data["title"])
    paras = data["lede"] if isinstance(data["lede"], list) else [data["lede"]]
    lede = f'<p id="lin-lede">{esc(paras[0])}</p>' + "".join(f"<p>{esc(p)}</p>" for p in paras[1:])
    new = new.replace('<p id="lin-lede"></p>', lede, 1)
    new = re.sub(
        r'(<a id="lin-article" href=")[^"]*(")',
        lambda m: m.group(1) + esc(base + data["article"]) + m.group(2),
        new,
        count=1,
    )
    new = re.sub(
        r'(<main\b[^>]*\bclass="[^"]*\blineage-page\b[^"]*")>',
        lambda m: f'{m.group(1)} style="--trunk:{esc(data["trunkColor"])}">',
        new,
        count=1,
    )
    if data.get("trunk"):
        new = new.replace(
            '<ol class="lane-steps" id="trunk"></ol>',
            f'<ol class="lane-steps" id="trunk">{lin.steps(data["trunk"])}</ol>',
            1,
        )
        new = _set_text(new, "split-label", data["split"])
        new = new.replace('id="split-label"', f'id="split-label" data-change="{esc(data["splitChange"])}"', 1)
    new = new.replace(root, f'<div class="lanes" id="lanes">{lin.lanes()}</div>', 1)
    table = data.get("table")
    if table is None:
        bounds = re.search(r'id="year" min="(\d+)" max="(\d+)"', new)
        if bounds is None:
            return None
        table = lin.railroad_table(int(bounds[1]), int(bounds[2]))
    new = new.replace('id="year-table"></table>', f'id="year-table">{lin.table(table)}</table>', 1)
    return _set_text(new, "table-note", table["note"])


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
    site, index = _read(dest, "data/site.json"), _read(dest, "search-index.json")
    if not page.is_file() or site is None or index is None:
        return False
    text = page.read_text(encoding="utf-8")
    new = render_sitemap(text, site, index, _base(text))
    if new is None:
        print("WARNING: no static content for sitemap/index.html: its Loading line has moved")
        return False
    page.write_text(new, encoding="utf-8")
    return True


def _base(text: str) -> str:
    m = _NAV_SRC.search(text)
    return m.group(1) if m else "../"


def add_pages(dest: Path) -> list[str]:
    """Fill each built page whose data file is there; the pages filled. A page whose markup has moved away from
    what this stage looks for gets a WARNING naming it."""
    jobs = [
        (ABOUT_REL, "data/about.json", render_about),
        (HISTORY_REL, "data/articles.json", render_history),
        (ARTICLES_REL, "data/articles.json", render_articles),
        (LAYOUT_REL, "data/layout-index-cats.json", render_layout),
    ]
    jobs += [(rel, data, render_lineage) for rel, data in LINEAGE.items()]
    done = []
    for rel, data_rel, render in jobs:
        page = dest / rel
        if not page.is_file():
            continue
        try:
            data = _read(dest, data_rel)
        except (json.JSONDecodeError, OSError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: {data_rel} cannot be read ({e})")
            continue
        text = page.read_text(encoding="utf-8")
        try:
            new = render(text, data, _base(text)) if data is not None else None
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
