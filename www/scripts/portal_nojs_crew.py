"""Stage 7b, crew pages: their content as plain HTML for visitors without JavaScript.

js/crew.js draws each crew page (crew sheets, YM-01, DS-01, station maps, TT-23, colors, EQ-01, spot sheets) from
data/crew.json. The build's node run (portal_nojs_shared.draw) runs it, and the built copy carries what it draws in
#crew-root (and #sheet-head), so a page reads the same with JavaScript off. With JavaScript the script replaces it
as before; the root carries data-static, and crew.js keeps the static copy when crew.json fails to load. crew.js
leaves out of the static copy the controls that need JavaScript (Print, Clear ticks, the map zoom and the orientation
toggle; a map links its drawing instead) and the source docx buttons (never on the public site).
"""

from __future__ import annotations

import re
from pathlib import Path

from portal_nojs_shared import NAV_SRC

# The "needs JavaScript" note before the root, and the root with its Loading line.
_CREW_NOTE = re.compile(r"\s*<noscript><style>#crew-root > p\.muted \{ display: none; \}</style>.*?</noscript>", re.S)
_CREW_ROOT = re.compile(r'<div id="crew-root"><p class="muted">Loading…</p></div>')
_SHEET_HEAD = re.compile(r'(<div class="sheet-head" id="sheet-head">).*?(</div>)', re.S)


def _fill(text: str, body: str, head: str | None) -> str:
    new = _CREW_ROOT.sub(lambda _m: f'<div id="crew-root" data-static>{body}</div>', text, count=1)
    if head is not None:
        new = _SHEET_HEAD.sub(lambda m: m.group(1) + head + m.group(2), new, count=1)
    return _CREW_NOTE.sub("", new, count=1)


def crew_pages(dest: Path) -> list[str]:
    """The built crew pages to draw, relative to dest: those with a HARTCrew.page call and a Loading line."""
    if not (dest / "data" / "crew.json").is_file():
        return []
    return [
        p.relative_to(dest).as_posix()
        for p in sorted((dest / "crew").rglob("*.html"))
        if "HARTCrew.page(" in (text := p.read_text(encoding="utf-8"))
        and _CREW_ROOT.search(text)
        and NAV_SRC.search(text)
    ]


def add_crew_pages(dest: Path, drawn: dict[str, dict]) -> list[str]:
    """Fill every drawn crew page; the pages filled. One whose data is missing gets a WARNING naming it."""
    done = []
    for name, page in drawn.items():
        if not name.startswith("crew/"):
            continue
        if page["errors"]:
            print(f"WARNING: no static content for {name}: {'; '.join(page['errors'])}")
            continue
        path = dest / name
        text = path.read_text(encoding="utf-8")
        head = page["html"].get("sheet-head")
        path.write_text(_fill(text, page["html"].get("crew-root", ""), head), encoding="utf-8")
        done.append(name)
    return done
