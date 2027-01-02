from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from portal_nojs_shared import esc

DIFF_REL = Path("library/lcos-differences.html")
GUIDE_REL = Path("library/opspro-showcase-guide.html")
GUIDE_MD = Path("library/opspro-showcase-guide.md")
DATA_REL = "data/lcos-sheets.json"

_DIFF_FROM = re.compile(r'<noscript><p class="lcd-empty">This page needs JavaScript\.</p></noscript>\s*', re.S)
_DIFF_BODY = re.compile(r'(<div class="lcd-figs" id="lcd-figs">.*?<div id="lcd-more"></div>)', re.S)
_DIFF_SRC = '<span id="lcd-src"></span>'


def render_differences(text: str, drawn: dict) -> str | None:
    """drawn is what the page's own script writes (portal_nojs_shared.draw)."""
    if not _DIFF_FROM.search(text) or not _DIFF_BODY.search(text) or _DIFF_SRC not in text:
        return None
    if drawn["errors"]:
        raise ValueError("; ".join(drawn["errors"]))
    html, words = drawn["html"], drawn["text"]
    static = (
        "<noscript><style>.lcd-js { display: none; }</style>"
        f'<div class="lcd-figs">{html["lcd-figs"]}</div>'
        f'<h2>LCOS beyond JMRI</h2><p class="note">{esc(words["lcd-lessnote"])}</p>{html["lcd-less"]}'
        '<h2>LCOS more cautious than JMRI</h2><p class="lede">A safe difference: the head shows a lower aspect than '
        "the dispatcher's panel. Mostly a diverging route where LCOS gives yellow and JMRI Diverging Clear, or a route "
        f"LCOS cannot keep for this head and holds at red.</p>{html['lcd-more']}</noscript>"
    )
    m = _DIFF_BODY.search(text)
    assert m is not None
    new = text[: m.start()] + static + '<div class="lcd-js">' + m.group(0) + "</div>" + text[m.end() :]
    new = _DIFF_FROM.sub("", new, count=1)
    return new.replace(_DIFF_SRC, f'<span id="lcd-src">{esc(words["lcd-src"])}</span>', 1)


_GUIDE_BODY = '<div class="walk-body" id="walk-body"><p>Loading the walkthrough&hellip;</p></div>'


def render_guide(text: str, body: str) -> str | None:
    """body is the guide as js/md-view.js draws it."""
    if _GUIDE_BODY not in text or "#walk-body { display: none; }" in text:
        return None
    static = (
        "<noscript><style>.walk-tools, #goals, #walk-body { display: none; }</style>"
        f'<div class="walk-body">{body}</div></noscript>'
    )
    return text.replace(_GUIDE_BODY, _GUIDE_BODY + static, 1)


def add_pages(dest: Path, drawn: dict[str, dict]) -> list[str]:
    done = []
    jobs: list[tuple[Path, Path, Callable[[str], str | None]]] = [
        (DIFF_REL, Path(DATA_REL), lambda text: render_differences(text, drawn[DIFF_REL.as_posix()])),
        (GUIDE_REL, GUIDE_MD, lambda text: render_guide(text, drawn[GUIDE_MD.as_posix()]["html"]["md"])),
    ]
    for rel, src, render in jobs:
        page = dest / rel
        if not page.is_file():
            continue
        if not (dest / src).is_file():
            print(f"WARNING: no static content for {rel.as_posix()}: {src.as_posix()} is missing")
            continue
        try:
            new = render(page.read_text(encoding="utf-8"))
        except (KeyError, TypeError, IndexError, ValueError) as e:
            print(f"WARNING: no static content for {rel.as_posix()}: its data has no {e!r}")
            continue
        if new is None:
            print(f"WARNING: no static content for {rel.as_posix()}: its empty content markup has moved")
            continue
        page.write_text(new, encoding="utf-8")
        done.append(rel.as_posix())
    return done
