"""Stage 7b, crew pages: their content as plain HTML for visitors without JavaScript (the shelf: portal_nojs_photos.py).

js/crew.js draws each crew page (crew sheets, YM-01, DS-01, station maps, TT-23, colors, EQ-01, spot sheets) from
data/crew.json. build_crew_static.js runs it under node, once for all the pages, and the built copy carries what it
draws in #crew-root (and #sheet-head), so a page reads the same with JavaScript off. With JavaScript the script
replaces it as before; the root carries data-static, and crew.js keeps the static copy when crew.json fails to load.
crew.js leaves out of the static copy the controls that need JavaScript (Print, Clear ticks, the map zoom and the
orientation toggle; a map links its drawing instead) and the source docx buttons (never on the public site).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

DRAW = Path(__file__).with_name("build_crew_static.js")
# The page's HARTCrew.page(kind, id) call, as crew_pages_test.js finds it.
_PAGE_CALL = re.compile(r'HARTCrew\.page\("([\w-]+)", "([\w-]*)"\)')
_NAV_SRC = re.compile(r"""<script\b[^>]*\bsrc=["']((?:\.\./)*|/)js/nav\.js(?:\?[^"']*)?["']""")
# The "needs JavaScript" note before the root, and the root with its Loading line.
_CREW_NOTE = re.compile(r"\s*<noscript><style>#crew-root > p\.muted \{ display: none; \}</style>.*?</noscript>", re.S)
_CREW_ROOT = re.compile(r'<div id="crew-root"><p class="muted">Loading…</p></div>')
_SHEET_HEAD = re.compile(r'(<div class="sheet-head" id="sheet-head">).*?(</div>)', re.S)


def esc(s: object) -> str:
    """HARTOps.esc: &, <, > and the double quote."""
    return (
        ("" if s is None else str(s))
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _fill(text: str, body: str, head: str | None) -> str:
    new = _CREW_ROOT.sub(lambda _m: f'<div id="crew-root" data-static>{body}</div>', text, count=1)
    if head is not None:
        new = _SHEET_HEAD.sub(lambda m: m.group(1) + head + m.group(2), new, count=1)
    return _CREW_NOTE.sub("", new, count=1)


def render_pages(pages: dict[str, str], data: dict) -> dict[str, str]:
    """The built crew pages among pages (name: text) with their content filled in. A page that is not a crew page (no
    HARTCrew.page call or Loading line) is left out, and so is one whose data is missing, with a WARNING naming it."""
    calls = []
    for name, text in pages.items():
        call, nav = _PAGE_CALL.search(text), _NAV_SRC.search(text)
        if call and nav and _CREW_ROOT.search(text):
            calls.append((name, {"kind": call[1], "id": call[2], "base": nav[1]}))
    if not calls:
        return {}
    run = subprocess.run(
        ["node", str(DRAW)],
        input=json.dumps({"data": data, "pages": [c for _, c in calls]}),
        stdout=subprocess.PIPE,
        encoding="utf-8",
        check=True,
    )
    done = {}
    for (name, call), drawn in zip(calls, json.loads(run.stdout)):
        if "error" in drawn:
            print(f"WARNING: no static content for {name} ({call['kind']} {call['id']!r}): {drawn['error']}")
        else:
            done[name] = _fill(pages[name], drawn["root"], drawn["head"])
    return done


def add_crew_pages(dest: Path) -> list[str]:
    """Fill every built crew page; the pages filled, relative to dest."""
    crew = dest / "data" / "crew.json"
    if not crew.is_file() or not (dest / "crew").is_dir():
        return []
    data = json.loads(crew.read_text(encoding="utf-8"))
    pages = {
        p.relative_to(dest).as_posix(): p.read_text(encoding="utf-8") for p in sorted((dest / "crew").rglob("*.html"))
    }
    done = render_pages(pages, data)
    for name, text in done.items():
        (dest / name).write_text(text, encoding="utf-8")
    return list(done)
