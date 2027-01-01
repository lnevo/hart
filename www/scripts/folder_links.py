"""The last page stage of the site build: links name a folder page by its folder (crew/), not crew/index.html.

Both addresses serve the same page, and the canonical tag names the folder, so a link to index.html only gives search
engines a second copy to crawl. The sources keep index.html, which the earlier stages match pages by; search-index.json
keeps it too, and js/search.js and sitemap/index.html drop it as they draw. admin/ is signed-in only and is left alone.
"""

from __future__ import annotations

import re
from pathlib import Path

_PATH = r"(?P<dir>(?:[\w.-]*/)*)index\.html(?=[\"'#?])"
_PAGE = re.compile(r"(?P<lead>\bhref=[\"']|\bhref:\s*[\"']|\burl=)" + _PATH)
_DATA = re.compile(r"(?P<lead>\"(?:href|hartHref|page|more)\":\s*\")" + _PATH)


def _folder(m: re.Match[str]) -> str:
    return m["lead"] + (m["dir"] or "./")


def page_text(text: str) -> str:
    return _PAGE.sub(_folder, text)


def data_text(text: str) -> str:
    return _DATA.sub(_folder, text)


def stage(dest: Path) -> int:
    """Rewrite the built pages and data/*.json under dest; the number of files changed."""
    pages = [p for p in dest.rglob("*.html") if p.relative_to(dest).parts[0] != "admin"]
    changed = 0
    for files, rewrite in ((pages, page_text), ((dest / "data").glob("*.json"), data_text)):
        for path in files:
            text = path.read_text(encoding="utf-8")
            if (new := rewrite(text)) != text:
                path.write_text(new, encoding="utf-8")
                changed += 1
    return changed
