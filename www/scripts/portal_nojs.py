"""Stage 7b of the site build (prepare_site.py): what a page shows when JavaScript is off or fails.

Every portal page carries an empty <header data-ops-header> and <footer data-ops-footer> that js/nav.js
(mountChrome) fills. In the built copy the header gets the skip link and the brand link home, as nav.js draws them,
with the section links from data/site.json "nav" (each section's "sub" entries after it) in a <noscript>, and the
footer gets the line nav.js writes. mountChrome replaces both with innerHTML, so a page with JavaScript ends up with
the same chrome and no second set of links. A page's <main> with no id gets id="main", the skip link's target.

Prototype, the LCOS differences page and the walkthrough carry what their own scripts write, run once under node (build_static.js). The lineage charts and the Layout
Explorer are drawn by portal_nojs_pages.py; the lineage script operates on the chart and table this stage writes.

Reads the built tree only (data/site.json after the scrub stage, so engDesk and the localhost tools are gone).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import portal_nojs_library
import portal_nojs_pages
import portal_nojs_photos
import portal_nojs_wiring
from portal_nojs_shared import NAV_SRC, draw, esc

_MAIN = re.compile(r"<main\b([^>]*)>")
_EMPTY_HEADER = re.compile(r"(<header\b[^>]*\bdata-ops-header\b[^>]*>)\s*(</header>)")
_EMPTY_FOOTER = re.compile(r"(<footer\b[^>]*\bdata-ops-footer\b[^>]*>)\s*(</footer>)")
_SECTION_NAV = re.compile(r'\bdata-section-nav="([^"]+)"')
SECTION_LINKS = {"history", "operators", "behind", "ai"}  # the four links in nav.js


def header_html(site: dict, base: str, main_id: str = "main", section_page: str = "") -> str:
    """Skip link and brand link home (nav.js headerHtml's markup), then the section links with each section's sub
    entries after it, shown only without JavaScript. No skip link when the page has no <main> (main_id empty)."""

    def link(item: dict, current: str = "") -> str:
        attr = f' aria-current="{current}"' if current else ""
        return f'<a href="{esc(base + item["href"])}"{attr}>{esc(item["label"])}</a>'

    sections, menu = [], []
    for item in site.get("nav", []):
        if item.get("id") == "home":
            continue
        pages = item.get("pages") or []
        if section_page and item.get("id") in SECTION_LINKS:
            current = "page" if section_page == item["id"] or section_page in pages[:1] else ""
            if not current and section_page in pages:
                current = "true"
            sections.append(link(item, current))
        else:
            menu.append(link(item))
        menu.extend(link(sub) for sub in item.get("sub") or [])
    links = "".join(menu)
    if sections:
        nav = (
            '<nav class="sections" aria-label="Sections">' + "".join(sections) + "</nav>"
            '<details class="static-site-menu"><summary>Menu</summary>'
            f'<nav class="nav-panel" aria-label="Primary">{links}</nav></details>'
        )
    else:
        nav = (
            '<nav class="nav" aria-label="Primary" style="display:flex;flex-wrap:wrap;gap:0.3rem 1rem;'
            f'font-weight:600">{links}</nav>'
        )
    skip = f'<a class="skip-link" href="#{esc(main_id)}">Skip to content</a>' if main_id else ""
    return (
        skip + '<div class="site-header-inner">'
        f'<a class="brand" href="{esc(base)}index.html">HART<span>Railroad · Neville Island</span></a>'
        f"<noscript>{nav}</noscript></div>"
    )


def footer_html(site: dict, base: str) -> str:
    """The footer line mountChrome writes (the public site has no engineering desk link)."""
    about = next((n for n in site.get("nav", []) if n.get("id") == "about"), None)
    out = "HART Railroad · Neville Island"
    if about:
        out += f' · <a href="{esc(base + about["href"])}">About</a>'
    ch = site.get("channels") or {}
    follow = [
        f'<a href="{esc(ch[k])}">{label}</a>'
        for k, label in (("youtube", "YouTube"), ("tiktok", "TikTok"))
        if ch.get(k)
    ]
    if follow:
        out += ' · <span class="follow">Follow along: ' + " · ".join(follow) + "</span>"
    return out


def add_static_chrome(dest: Path) -> int:
    """Fill each built page's empty header and footer; the number of pages changed."""
    site = json.loads((dest / "data" / "site.json").read_text(encoding="utf-8"))
    changed = 0
    for page in sorted(dest.rglob("*.html")):
        text = page.read_text(encoding="utf-8")
        m = NAV_SRC.search(text)
        header = _EMPTY_HEADER.search(text) if m else None
        if not m or not header:
            continue
        base = m.group(1)
        main_id, new = main_target(text)
        opt_in = _SECTION_NAV.search(header.group(1))
        section_page = opt_in.group(1) if opt_in else ""
        chrome = header_html(site, base, main_id, section_page)
        new = _EMPTY_HEADER.sub(lambda h: h.group(1) + chrome + h.group(2), new, count=1)
        new = _EMPTY_FOOTER.sub(lambda f: f.group(1) + footer_html(site, base) + f.group(2), new, count=1)
        if new != text:
            page.write_text(new, encoding="utf-8")
            changed += 1
    return changed


def main_target(text: str) -> tuple[str, str]:
    """(the skip link's target, the page): the first <main>'s id, after giving it id="main" when it has none, as
    nav.js mountSkipTarget does; ("", page) when the page has no <main>."""
    m = _MAIN.search(text)
    if not m:
        return "", text
    found = re.search(r"""\bid=["']([^"']+)["']""", m.group(1))
    if found:
        return found.group(1), text
    return "main", text[: m.start()] + f'<main id="main"{m.group(1)}>' + text[m.end() :]


def nojs_stage(dest: Path) -> None:
    """Stage 7b: the static header and footer on every page, and the content of
    Prototype, the lineage charts, the Layout Explorer, Photos, the Device
    the library pages and the wiring viewer's zone table."""
    n = add_static_chrome(dest)
    # One node run draws every page whose static copy is what the browser's own scripts write.
    own = (
        portal_nojs_pages.HISTORY_REL,
        portal_nojs_library.DIFF_REL,
    )
    guide = portal_nojs_library.GUIDE_MD.as_posix() if (dest / portal_nojs_library.GUIDE_MD).is_file() else None
    drawn = draw(
        dest,
        [p.as_posix() for p in own if (dest / p).is_file()],
        guide,
    )
    pages = (
        portal_nojs_pages.add_pages(dest, drawn)
        + portal_nojs_photos.add_pages(dest)
        + portal_nojs_library.add_pages(dest, drawn)
        + portal_nojs_wiring.add_pages(dest)
    )
    print(f"No-JS fallbacks: header and footer on {n} pages" + (f", content on {', '.join(pages)}" if pages else ""))
