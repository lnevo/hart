from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from portal_nojs_crew import esc

_PUB_NOTE = re.compile(r"\s*<noscript><style>#pub-shelf > p\.muted \{ display: none; \}</style>.*?</noscript>", re.S)
_PUB_ROOT = re.compile(r'<div id="pub-shelf"><p class="muted">Loading…</p></div>')
DOCS_REL = Path("docs/index.html")


def encode_uri(s: str) -> str:
    return quote(s, safe=";,/?:@&=+$-_.!~*'()#")


def shelf_html(data: dict, base: str) -> str:
    def resolve(rel):
        return base + rel if rel else ""

    def item(d):
        acts = []
        if d.get("page"):
            acts.append(f'<a class="btn" href="{esc(resolve(d["page"]))}">Open</a>')
        if d.get("pdf"):
            acts.append(
                f'<a class="btn{" btn-ghost" if d.get("page") else ""}" href="{esc(encode_uri(resolve(d["pdf"])))}">Download PDF</a>'
            )
        r = str(d["revision"]) if d.get("revision") else ""
        rev = (r if re.match(r"^(v|Rev)", r) else "Rev " + r) if r else ""
        return (
            f'<li><p class="pub-no">{esc(d.get("pub") or "—")}<small>{esc(rev)}</small></p>'
            f"<div><h3>{esc(d.get('title'))}</h3><p>{esc(d.get('blurb'))}</p></div>"
            f'<div class="actions">{"".join(acts)}</div></li>'
        )

    items = data.get("items") or []
    out = []
    for g in data.get("groups") or []:
        rows = [d for d in items if d.get("group") == g.get("id")]
        if rows:
            out.append(
                f'<section class="shelf-group" id="{esc(g["id"])}"><h2>{esc(g.get("label"))}</h2>'
                + (f'<p class="muted small">{esc(g["note"])}</p>' if g.get("note") else "")
                + '<ul class="shelf">'
                + "".join(item(d) for d in rows)
                + "</ul></section>"
            )
    return "".join(out)


def add_shelf(dest: Path) -> bool:
    page = dest / DOCS_REL
    if not page.is_file():
        return False
    """Fill the built shelf; False, with a WARNING, when its Loading line or publications.json is missing or the data
    does not fit."""
    text = page.read_text(encoding="utf-8")
    pubs = dest / "data" / "publications.json"
    if not _PUB_ROOT.search(text) or not pubs.is_file():
        print(
            f"WARNING: no static shelf on {DOCS_REL}: "
            + ("data/publications.json is missing" if _PUB_ROOT.search(text) else "#pub-shelf has no Loading line")
        )
        return False
    data = json.loads(pubs.read_text(encoding="utf-8"))
    try:
        shelf = shelf_html(data, "../")
    except (KeyError, TypeError) as e:
        print(f"WARNING: no static shelf on {DOCS_REL}: publications.json has no {e!r}")
        return False
    new = _PUB_ROOT.sub(lambda _m: f'<div id="pub-shelf" data-static>{shelf}</div>', text, count=1)
    items = data.get("items") or []
    links = "".join(
        f'<li><a href="#{esc(g["id"])}">{esc(g.get("label"))}</a></li>'
        for g in data.get("groups") or []
        if any(d.get("group") == g.get("id") for d in items)
    )
    if links:
        new = new.replace(
            '<nav class="jump" id="page-jump" aria-label="On this page" hidden></nav>',
            f'<nav class="jump" id="page-jump" aria-label="On this page"><p class="jump-label">On this page</p><ul>{links}</ul></nav>',
            1,
        )
    new = new.replace(
        '<p class="muted" id="pub-lede"></p>', f'<p class="muted" id="pub-lede">{esc(data.get("lede"))}</p>', 1
    )
    page.write_text(_PUB_NOTE.sub("", new, count=1), encoding="utf-8")
    return True
