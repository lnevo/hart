"""Stage 7b, About, Prototype, Articles, lineage charts and the Layout Explorer as plain HTML.

about/ draws its sections from data/about.json, history/ and articles/ their links from data/articles.json, plants/ and railroads/
their charts from data/plants-lineage.json and data/chartiers-lineage.json (js/lineage.js), and layout/ its map from
data/layout-index-cats.json (js/layout-explorer.js). The built copy carries the same content in the markup and classes
the page scripts write, so a page reads the same with JavaScript off. With JavaScript the scripts redraw it as before;
the root (on the Layout Explorer, #layout-meta) carries data-static, and a failed JSON load keeps the static copy
instead of the error box.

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
# Lineage pages: page, then its data file (the HARTLineage.mount call names it; this is checked by the tests).
LINEAGE = {
    Path("plants/index.html"): "data/plants-lineage.json",
    Path("railroads/index.html"): "data/chartiers-lineage.json",
}

_ABOUT_ROOT = re.compile(r'<div id="about-sections"><p class="muted">Loading…</p></div>')
_READING = re.compile(r'(<ul\b[^>]*\bid="reading-list"[^>]*>).*?(</ul>)', re.S)
_ART_ROOT = re.compile(r'<div class="catalog-grid" id="art-grid"><p class="muted">Loading…</p></div>')
_ART_NOTE = re.compile(r"\s*<noscript><style>#art-grid > p\.muted \{ display: none; \}</style>.*?</noscript>", re.S)
_LIN_NOTE = re.compile(r"\s*<noscript><p class=\"small\">The chart needs JavaScript\..*?</noscript>", re.S)
_SITEMAP_ROOT = re.compile(
    r'<div id="sitemap-sections"><p class="muted">Loading…</p></div>\s*<noscript>.*?</noscript>', re.S
)
_LAYOUT_NOTE = re.compile(r"<noscript><style>#layout-meta \{ display: none; \}</style>.*?</noscript>", re.S)
_LAYOUT_META = re.compile(r'<p class="muted" id="layout-meta">Loading layout map…</p>')

# Without JavaScript: the lineage chart's year table shows under the lanes (its tabs and year picker do nothing),
# and the Layout Explorer shows the whole board at the page's width with its controls hidden.
LIN_NOSCRIPT_TABLE = (
    "<noscript><style>.lineage-page .year-pick, .lineage-page .panel-tabs { display: none; }"
    " #panel-years[hidden] { display: block !important; }</style></noscript>"
)
LIN_NOSCRIPT = (
    "<noscript><style>.lineage-page .year-pick, .lineage-page .panel-tabs { display: none; }</style></noscript>"
)
LAYOUT_NOSCRIPT = (
    "<noscript><style>.explorer-page .toolbar, .explorer-page .map-hint, #detail, #page-jump { display: none; }"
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
        f'<tr><th scope="row">{esc(cp or "No control point")}</th><td>{len(v["switch"])}</td><td>{len(v["mast"])}</td></tr>'
        for cp, v in by.items()
    )
    return (
        '<h2>The map by control point</h2><div class="table-wrap"><table class="data-table"><thead><tr>'
        '<th scope="col">Control point</th><th scope="col">Switches</th><th scope="col">Masts</th></tr></thead>'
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
        out += (
            '<p class="about-links muted">See also: '
            + " · ".join(links)
            + "</p>"
        )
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
    links = "".join(f'<li><a href="#{i}">{esc(h)}</a></li>' for i, h in heads)
    return new.replace(
        '<nav class="jump" id="page-jump" aria-label="On this page" hidden></nav>',
        f'<nav class="jump" id="page-jump" aria-label="On this page"><p class="jump-label">On this page</p><ul>{links}</ul></nav>',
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
            f'<strong>{esc(item.get("title"))}</strong>{blurb}</span></a></li>'
        )
    if not rows:
        return text
    return _READING.sub(lambda m: m.group(1) + "".join(rows) + m.group(2), text, count=1)


def render_articles(text: str, data: dict, base: str = "../") -> str | None:
    if not _ART_ROOT.search(text):
        return None
    cards, kinds, seen = [], [], set()
    for a in data.get("items") or []:
        kind = a.get("kind") or ""
        ident = ""
        if _kind_id(kind) != "kind-" and _kind_id(kind) not in seen:
            seen.add(_kind_id(kind))
            kinds.append(kind)
            ident = _kind_id(kind)
        attr = f' id="{ident}"' if ident else ""
        cards.append(
            f'<article class="catalog-card"{attr}><p class="kind">{esc(kind)}</p><h2 id="{_art_id(a.get("title"))}">{esc(a.get("title"))}'
            f'</h2><p>{esc(a.get("blurb"))}</p><div class="actions"><a class="btn" href="'
            f'{esc(base + a["href"])}">Read</a></div></article>'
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
        logo = (
            f'<img src="{esc(self.base + c["logo"])}" alt="{esc(c.get("name"))} logo" loading="lazy">'
            if c.get("logo")
            else f'<span class="wordmark">{esc(c.get("wordmark") or c.get("name"))}</span>'
        )
        maybe = f' data-maybe="{esc(c["maybe"][0])}-{esc(c["maybe"][1])}"' if c.get("maybe") else ""
        frm = "" if c.get("from") is None else c["from"]
        to = 9999 if c.get("to") is None else c["to"]
        return (
            f'<article class="lin-card" data-from="{esc(frm)}" data-to="{esc(to)}"{maybe}>'
            f'<div class="lin-logo">{logo}</div>'
            '<div class="lin-body">'
            + ('<p class="under">Under PC&amp;C</p>' if c.get("pcc") else "")
            + f'<h3>{esc(c.get("name"))}</h3><p class="yrs">{esc(c.get("years"))}</p>'
            f'<p class="made">{esc(c.get("made"))}</p>'
            + (f'<p class="note">{esc(c["note"])}</p>' if c.get("note") else "")
            + "</div></article>"
        )

    def step(self, s: dict) -> str:
        return (
            f'<li class="handoff"><span>{esc(s["handoff"])}</span></li>'
            if s.get("handoff")
            else f"<li>{self.card(s)}</li>"
        )

    def steps(self, items) -> str:
        return "".join(self.step(s) for s in items or [])

    @staticmethod
    def end_box(end) -> str:
        if not end:
            return ""
        is_open = end.get("state") == "open"
        return (
            f'<li class="handoff"><span>Today</span></li><li><p class="lane-end{" is-open" if is_open else ""}">'
            f"<b>{'Still here' if is_open else 'Ended'}</b>{esc(end.get('text'))}</p></li>"
        )

    @staticmethod
    def lane_style(l: dict, extra: str = "") -> str:
        return ' style="' + (f"--lane:{esc(l['color'])};" if l.get("color") else "") + extra + '"'

    def lane(self, l: dict, i: int, merge) -> str:
        if l.get("hart"):
            hart = (
                f'<a href="{esc(self.base + (l.get("hartHref") or "briefing/index.html#industries"))}">'
                f"On HART: {esc(l['hart'])}</a>"
            )
        elif l.get("link"):
            hart = f'<a href="{esc(self.base + l["link"]["href"])}">{esc(l["link"]["label"])}</a>'
        else:
            hart = ""
        merges = bool(merge) and l.get("id") in (merge.get("lanes") or [])
        place = f"grid-column:{i + 1};grid-row:{'1' if merges else '1 / span 2'};" if merge else ""
        lid = esc(l.get("id"))
        return (
            f'<section class="lane{" merges" if merges else ""}" data-lane="{lid}" aria-labelledby="lane-{lid}"'
            + self.lane_style(l, place)
            + ">"
            f'<div class="lane-head"><h2 id="lane-{lid}">{esc(l.get("title"))}</h2>{hart}</div>'
            f'<ol class="lane-steps">{self.steps(l.get("steps"))}{self.end_box(l.get("end"))}</ol>'
            + ('<div class="lane-tail" aria-hidden="true"></div>' if merges else "")
            + "</section>"
        )

    def merge_block(self, m: dict, lanes: list) -> str:
        ids = [l.get("id") for l in lanes]
        cols = [ids.index(i) + 1 if i in ids else 0 for i in m.get("lanes") or []]
        a, b = min(cols), max(cols)
        return (
            f'<section class="merge" aria-label="{esc(m.get("label"))}" style="--k:{b - a + 1};'
            f'grid-column:{a} / {b + 1};grid-row:2;">'
            '<div class="merge-join" aria-hidden="true"><span class="bar"></span></div>'
            f'<p class="merge-label">{esc(m.get("label"))}</p>'
            f'<ol class="lane-steps">{self.steps(m.get("steps"))}{self.end_box(m.get("end"))}</ol></section>'
        )

    def lanes(self) -> str:
        """renderLanes() with every lane shown (the line filter's default)."""
        lanes = self.d.get("lanes") or []
        merge = self.d.get("merge") if (self.d.get("merge") or {}).get("lanes") else None
        last = max((i for i, l in enumerate(lanes) if merge and l.get("id") in merge["lanes"]), default=-1)
        out = []
        for i, l in enumerate(lanes):
            out.append(self.lane(l, i, merge))
            if merge and i == last:
                out.append(self.merge_block(merge, lanes))
        return "".join(out)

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
    if 'id="trunk"' not in text or '<div class="lanes" id="lanes"></div>' not in text:
        return None
    lin = Lineage(data, base)
    lanes = data.get("lanes") or []
    new = text
    if data.get("title"):
        new = _set_text(new, "lin-title", data["title"])
    lede = data.get("lede")
    paras: list = lede if isinstance(lede, list) else [lede or ""]
    new = _set_text(new, "lin-lede", paras[0] if paras else "")
    if len(paras) > 1:
        extra = "".join(f'<p class="section-note" data-lede>{esc(p)}</p>' for p in paras[1:])
        new = re.sub(r'(<p class="section-note" id="lin-lede">[^<]*</p>)', lambda m: m.group(1) + extra, new, count=1)
    if data.get("article"):
        new = re.sub(
            r'(<a id="lin-article" href=")[^"]*(")',
            lambda m: m.group(1) + esc(base + data["article"]) + m.group(2),
            new,
            count=1,
        )
    style = (f"--trunk:{esc(data['trunkColor'])};" if data.get("trunkColor") else "") + f"--n:{len(lanes) or 1};"
    has_trunk = bool(data.get("trunk"))
    # The chrome stage may already have given <main> its id="main".
    new = re.sub(
        r'<main\b([^>]*?) class="lineage-page">',
        lambda m: f'<main{m.group(1)} class="lineage-page{"" if has_trunk else " no-trunk"}" style="{style}">',
        new,
        count=1,
    )
    if has_trunk:
        new = re.sub(
            r'(<ol class="trunk" id="trunk"[^>]*>)(</ol>)',
            lambda m: m.group(1) + lin.steps(data["trunk"]).replace("<h3>", '<h3 aria-level="2">') + m.group(2),
            new,
            count=1,
        )
        new = _set_text(new, "split-label", data.get("split") or "")
    else:
        new = re.sub(r'<ol class="trunk" id="trunk"', '<ol class="trunk" id="trunk" hidden', new, count=1)
        new = new.replace('<div class="split" aria-hidden="true">', '<div class="split" aria-hidden="true" hidden>', 1)
    merge = bool((data.get("merge") or {}).get("lanes"))
    new = new.replace(
        '<div class="lanes" id="lanes"></div>',
        f'<div class="lanes{" has-merge" if merge else ""}" id="lanes" data-static>{lin.lanes()}</div>',
        1,
    )
    table = data.get("table") or {}
    if table.get("rows"):
        new = re.sub(
            r'(<table class="data-table lineage-table" id="year-table">)(</table>)',
            lambda m: m.group(1) + lin.table(table) + m.group(2),
            new,
            count=1,
        )
        new = _set_text(new, "table-note", table.get("note") or "")
        note = LIN_NOSCRIPT_TABLE
    else:
        new = new.replace('<div class="panel-tabs" role="tablist"', '<div class="panel-tabs" role="tablist" hidden', 1)
        note = LIN_NOSCRIPT
    return _LIN_NOTE.sub(lambda _m: note, new, count=1)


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
    new = _LAYOUT_META.sub(lambda _m: f'<p class="muted" id="layout-meta" data-static>{esc(meta)}</p>', text, count=1)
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
    sections = []
    for g in sitemap_groups(site, index):
        items = "".join(
            ('<li class="is-hub">' if r["url"] == g["hub"] else "<li>")
            + f'<a href="{esc(base + r["url"])}">{esc(r["title"])}</a></li>'
            for r in g["items"]
        )
        sections.append(
            f'<section class="panel"><h2>{esc(g["label"])}</h2><ul class="sitemap-list">{items}</ul></section>'
        )
    block = (
        '<div id="sitemap-sections"><noscript><style>#sitemap-sections > p.muted { display: none; }</style>'
        + "".join(sections)
        + '</noscript><p class="muted">Loading…</p></div>'
    )
    return _SITEMAP_ROOT.sub(lambda _m: block, text, count=1)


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
