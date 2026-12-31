"""Stage 7b, what its builders share: the node run of the browser's own scripts, and filling a built page.

build_static.js runs the scripts under node, once for every page and table that stage 7b has drawn that way.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

DRAW = Path(__file__).with_name("build_static.js")
# The same match nav.js base() makes: the ../ (or /) in front of the page's js/nav.js.
NAV_SRC = re.compile(r"""<script\b[^>]*\bsrc=["']((?:\.\./)*|/)js/nav\.js(?:\?[^"']*)?["']""")
_EMPTY_JUMP = re.compile(r'(<nav class="(?:jump|contents)" id="page-jump" aria-label="On this page") hidden>(</nav>)')


def esc(s: object) -> str:
    """HARTOps.esc: &, <, > and the double quote."""
    return (
        ("" if s is None else str(s))
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def draw(dest: Path, pages: list[str], md: str | None = None, roster: str | None = None) -> dict[str, dict]:
    """What the scripts write on each built page, js/md-view.js on the Markdown file md and js/roster.js on the
    device list roster: by path relative to dest, {"html": {id: innerHTML}, "text": {id: textContent}, "errors": []}."""
    if not (pages or md or roster):
        return {}
    run = subprocess.run(
        ["node", str(DRAW)],
        input=json.dumps({"root": str(dest), "pages": pages, "md": md, "roster": roster}),
        stdout=subprocess.PIPE,
        encoding="utf-8",
        check=True,
    )
    return json.loads(run.stdout)


def read_json(dest: Path, rel: str):
    p = dest / rel
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def page_base(text: str) -> str:
    m = NAV_SRC.search(text)
    return m.group(1) if m else "../"


def set_text(text: str, el_id: str, value: str) -> str:
    """Fill an element's text by id (the page's textContent = …), when the tag holds no markup."""
    pat = re.compile(r'(<(\w+)\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*>)[^<]*(</\2>)')
    return pat.sub(lambda m: m.group(1) + esc(value) + m.group(3), text, count=1)


def fill_jump(text: str, jump: str) -> str:
    """Show the page's jump list, when its script put a link in it."""
    if "<li>" not in jump:
        return text
    return _EMPTY_JUMP.sub(lambda m: m.group(1) + ">" + jump + m.group(2), text, count=1)
