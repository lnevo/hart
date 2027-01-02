#!/usr/bin/env hart-python
"""make ready's UX ratchet on changed www/ pages, rules that need no Chrome (docs/pipeline-map/checks-and-remote.md)."""

from __future__ import annotations

import argparse
import functools
import posixpath
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ux_facts  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
WWW = "www/"
# why: the UX rubric covers the public site; www/admin/ is private, behind sign-in, and out of scope
PRIVATE = "www/admin/"
# why: temporary hand-made pages, owner will remove them; benchwork/ is a hand-made unlisted tool (public by URL)
HAND_MADE = ("www/agents/", "www/option/", "www/benchwork/")
PAGE = re.compile(r"\.html?$")
ASSET = re.compile(r"\.(css|js)$")
# why: the same words and file pattern as www/scripts/ux_probe.js images(); a missing alt is axe's image-alt
GENERIC = re.compile(r"^(image|img|photo|picture|graphic|icon|pic|thumbnail|untitled|alt)( \d+)?$", re.I)
FILE = re.compile(r"\.(jpe?g|png|gif|webp|avif|svg|bmp|tiff?)$", re.I)
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.I)
SKIP_TEXT = {"script", "style", "template"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
AREAS = ("navigation", "clarity", "consistency", "links")
Show = Callable[[str, str], str | None]


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, dict[str, str]]] = []
        self.meta: set[str] = set()
        self.lang = False
        self.h1 = self.h2 = 0
        self.ids: set[str] = set()
        self.links: list[str] = []
        self.assets: list[str] = []
        self.imgs: list[tuple[str | None, str, bool]] = []
        self.jump_links: dict[int, int] = {}
        self.text: list[str] = []
        self.opening: list[str] = []
        self.seen_h2 = False

    def inside(self, *names: str) -> bool:
        return any(tag in names for tag, _ in self.stack)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        for key in ("id", "name") if tag == "a" else ("id",):
            if a.get(key):
                self.ids.add(a[key])
        self.note_tag(tag, a)
        self.count_heading(tag, a)
        if tag not in VOID:
            self.stack.append((tag, a))

    def note_tag(self, tag: str, a: dict[str, str]) -> None:
        if tag == "html" and a.get("lang"):
            self.lang = True
        elif tag == "meta" and a.get("name", "").lower() in ("description", "viewport") and a.get("content"):
            self.meta.add(a["name"].lower())
        elif tag == "link":
            rels = a.get("rel", "").lower().split()
            if "stylesheet" in rels and a.get("href"):
                self.assets.append(a["href"])
        elif tag == "script" and a.get("src"):
            self.assets.append(a["src"])
        elif tag == "img":
            decorative = a.get("role") in ("presentation", "none") or a.get("aria-hidden") == "true"
            self.imgs.append((a.get("alt") if "alt" in a else None, a.get("src", ""), decorative or self.inside("a")))
        elif tag == "a" and a.get("href"):
            self.note_link(a["href"])

    def note_link(self, href: str) -> None:
        self.links.append(href)
        for i, (name, at) in enumerate(self.stack):
            jump = (name == "nav" and at.get("aria-label")) or "jump" in at.get("class", "").split()
            if jump and href.startswith("#") and len(href) > 1:
                self.jump_links[i] = self.jump_links.get(i, 0) + 1

    def count_heading(self, tag: str, a: dict[str, str]) -> None:
        hidden = "hidden" in a
        if tag == "h1" and not hidden:
            self.h1 += 1
        if tag == "h2" and not hidden:
            self.h2 += 1
            self.seen_h2 = True

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                if self.jump_links.get(i, 0) >= 2:
                    self.jump_links[-1] = 2  # why: a closed jump list stays found
                for k in [k for k in self.jump_links if k >= i]:
                    self.jump_links.pop(k)
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        if self.inside(*SKIP_TEXT) or any("hidden" in at for _, at in self.stack):
            return
        self.text.append(data)
        if self.inside("p") and self.inside("main") and not self.seen_h2 and not self.inside("nav", "footer", "figure"):
            self.opening.append(data)

    @property
    def has_jump(self) -> bool:
        return any(n >= 2 for n in self.jump_links.values())


def squash(parts: Iterable[str]) -> str:
    return " ".join(" ".join(parts).split())


def target(page: str, href: str) -> tuple[str, str] | None:
    if EXTERNAL.match(href) or "{" in href or "$" in href:
        return None
    url, _, fragment = href.partition("#")
    url = url.split("?")[0]
    if not url:
        return page, fragment
    joined = posixpath.normpath(
        posixpath.join(WWW, url.lstrip("/")) if url.startswith("/") else posixpath.join(posixpath.dirname(page), url)
    )
    if url.endswith("/") or not posixpath.splitext(joined)[1]:
        joined = posixpath.join(joined, "index.html")
    return joined, fragment


def faults(path: str, html: str, show: Callable[[str], str | None], areas: Mapping[str, Any]) -> dict[str, list[str]]:
    p = Page()
    p.feed(html)
    return {
        "navigation": navigation_faults(p, path, html, show, areas["navigation"]["jump_h2"]),
        "clarity": clarity_faults(p, areas["clarity"]),
        "consistency": consistency_faults(p),
        "links": [line for img in p.imgs if (line := alt_fault(*img))],
    }


def navigation_faults(p: Page, path: str, html: str, show: Callable[[str], str | None], jump_h2: int) -> list[str]:
    out = [f"{p.h2} h2s and no jump list"] if p.h2 >= jump_h2 and not p.has_jump else []
    for href in sorted(set(p.links)):
        got = target(path, href)
        if got is None or not got[0].startswith(WWW):
            continue
        file, fragment = got
        text = html if file == path else show(file)
        if text is None:
            out.append(f"broken link {href}")
        elif fragment.lower() not in ("", "top") and file.endswith((".html", ".htm")):
            ids = p.ids if file == path else page_of(text).ids
            if fragment not in ids:
                out.append(f"no id for {href}")
    return out


def clarity_faults(p: Page, c: Mapping[str, Any]) -> list[str]:
    out = []
    if len(rest := squash(p.text)) < c["min_chars"]:
        out.append(f"{len(rest)} characters with JS off")
    if len(opening := squash(p.opening)) < c["opening_chars"]:
        out.append(f"{len(opening)} characters of prose before the first h2")
    return out


def consistency_faults(p: Page) -> list[str]:
    # why: the site build (www/scripts/portal_head.py) adds the description and canonical link, so only the built page has them
    out = [k for k, ok in (("viewport", "viewport" in p.meta), ("lang", p.lang)) if not ok]
    if p.h1 != 1:
        out.append(f"{p.h1} h1 without JS")
    return out


def alt_fault(alt: str | None, src: str, named: bool) -> str | None:
    name = posixpath.basename(src.split("?")[0])
    stem = posixpath.splitext(name)[0]
    alt = " ".join((alt or "").split()) if alt is not None else None
    if alt is None:
        why = "missing"
    elif not alt:
        why = "" if named else "empty"
    elif FILE.search(alt) or (stem and alt.lower() == stem.lower() and re.search(r"[-_.]|\d{3}", stem)):
        why = "file name"
    else:
        why = "generic" if GENERIC.match(alt) else ""
    return f"alt {why} {alt!r} on {name}" if why else None


def page_of(html: str) -> Page:
    p = Page()
    p.feed(html)
    return p


def astro_source(path: str, read: Callable[[str], str | None]) -> str | None:
    """A page built from www/astro has no .html in git: its source stands in, with the shared parts that hold ids."""
    if not (path.startswith(WWW) and path.endswith(".html")):
        return None
    route = path[len(WWW) : -len(".html")].split("/")
    # why: a route file names its variable folder in brackets (crew/[id]/index.astro builds crew/ck1/)
    names = [route, *([*route[:i], "[id]", *route[i + 1 :]] for i in reversed(range(len(route) - 1)))]
    source = next(filter(None, (read(f"{WWW}astro/src/pages/{'/'.join(n)}.astro") for n in names)), None)
    parts = sorted((ROOT / WWW / "astro/src/components").rglob("*.astro")) if source else []
    return "\n".join([source, *(p.read_text(encoding="utf-8") for p in parts)]) if source else None


def git_show(commit: str, path: str) -> str | None:
    done = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"], capture_output=True, check=False)
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def on_disk(path: str) -> str | None:
    file = ROOT / path
    return file.read_text(encoding="utf-8", errors="replace") if file.is_file() else None


class GitError(Exception):
    pass


def git_lines(*args: str) -> list[str]:
    done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {done.stderr.strip()[:200]}")
    return done.stdout.split()


def name_status(tokens: list[str]) -> tuple[list[str], dict[str, str]]:
    changed: list[str] = []
    renamed: dict[str, str] = {}
    i = 0
    while i < len(tokens):
        status = tokens[i]
        if status[:1] in "RC":
            old, new = tokens[i + 1], tokens[i + 2]
            changed.append(new)
            if status[0] == "R":
                renamed[new] = old
            i += 3
        else:
            changed.append(tokens[i + 1])
            i += 2
    return changed, renamed


def pages_loading(assets: set[str], pages: Iterable[str], show: Callable[[str], str | None]) -> set[str]:
    out = set()
    for page in pages:
        text = show(page)
        if text and any((t := target(page, ref)) and t[0] in assets for ref in page_of(text).assets):
            out.add(page)
    return out


@functools.cache
def card_rubric() -> dict[str, Any]:
    rubric: dict[str, Any] = ux_facts.load_rubric()
    return rubric


def card_areas() -> dict[str, Any]:
    areas: dict[str, Any] = card_rubric()["areas"]
    return areas


def site_path(page: str) -> str:
    return "/" + page[len(WWW) :].removesuffix("index.html")


def facts_check(reg: ux_facts.Register) -> Callable[[str, str], list[str]]:
    # why: the rubric scores the register's facts on the served page; the HTML in git is what a deploy serves
    def run(page: str, html: str) -> list[str]:
        path = site_path(page)
        got = ux_facts.read_page(html, path)
        return [f"fact {f.id}: {why}" for f in reg.facts if path in f.pages for why in ux_facts.misses(f, got)]

    return run


def card_facts() -> Callable[[str, str], list[str]] | None:
    if not (ROOT / ux_facts.FACTS).is_file():
        return None
    return facts_check(ux_facts.load())


@dataclass(frozen=True)
class Sources:
    show: Show
    all_pages: Callable[[], list[str]]
    disk: Callable[[str], str | None] = on_disk
    facts: Callable[[str, str], list[str]] | None = None


def check(
    changed: Iterable[str],
    base: str,
    sources: Sources,
    areas: Mapping[str, Any],
    renamed: Mapping[str, str] | None = None,
) -> tuple[list[str], list[str]]:
    show, disk = sources.show, sources.disk

    # why: the build writes some link targets (pipeline-map.html, media); a page is read from git only, so a new one has no base
    def target_of(commit: str) -> Callable[[str], str | None]:
        return lambda f: (
            show(commit, f) or disk(f) or astro_source(f, lambda p: show(commit, p) or disk(p))
        )  # why: a page built from www/astro is a link target, but has no .html to score

    www = [p for p in changed if p.startswith(WWW) and not p.startswith((PRIVATE, *HAND_MADE))]
    pages = {p for p in www if PAGE.search(p)}
    assets = {p for p in www if ASSET.search(p)}
    notes = []
    if assets:
        loaders = sorted(pages_loading(assets, sources.all_pages(), lambda f: show("HEAD", f)) - pages)
        if loaders:
            notes.append(
                f"{len(loaders)} pages load the changed CSS or JS; these rules read HTML only, so measure them with "
                f'make ux-measure PAGES="{" ".join(site_path(p) for p in loaders[:8])}" '
                "BASE=<a local server>"
            )
    failures = []
    for page in sorted(pages):
        now = show("HEAD", page)
        if now is None:
            continue  # why: a deleted page has nothing to measure
        head = faults(page, now, target_of("HEAD"), areas)
        # why: a moved page is compared with its old path, so faults it already had do not count as new
        was = show(base, (renamed or {}).get(page, page))
        before = faults(page, was, target_of(base), areas) if was is not None else None
        if sources.facts:
            # why: both sides are judged against HEAD's register, so only the page's change can add a fault
            head["facts"] = sources.facts(page, now)
            if before is not None and was is not None:
                before["facts"] = sources.facts(page, was)
        failures += worse(page, head, before)
    return failures, notes


def worse(page: str, head: Mapping[str, list[str]], before: Mapping[str, list[str]] | None) -> list[str]:
    out = []
    for area in head:
        if before is None and head[area]:
            out.append(f"{page}: new page, {area}: " + "; ".join(head[area][:4]))
        elif before is not None and len(head[area]) > len(before[area]):
            added = [f for f in head[area] if f not in before[area]] or head[area]
            out.append(f"{page}: {area} {len(before[area])} -> {len(head[area])} faults: " + "; ".join(added[:4]))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--base", help="the commit to compare with (default: the merge base with origin/main)")
    ap.add_argument("paths", nargs="*", help="changed paths (default: the branch's changes since the base)")
    a = ap.parse_args(argv)
    try:
        base = a.base or git_lines("merge-base", "HEAD", "origin/main")[0]
        diff = ("diff", "--name-status", "-M", base, "HEAD")
        changed, renamed = (a.paths, {}) if a.paths else name_status(git_lines(*diff))
        public = [p for p in changed if p.startswith(WWW) and not p.startswith((PRIVATE, *HAND_MADE))]
        if not any(PAGE.search(p) or ASSET.search(p) for p in public):
            print("ux-changed: no public www/ page, CSS or JS changed; skipped")
            return 0
        areas = card_areas()
        failures, notes = check(
            changed,
            base,
            Sources(
                git_show,
                lambda: git_lines("ls-files", "www/*.html", "www/**/*.html", f":!{PRIVATE}"),
                facts=card_facts(),
            ),
            areas,
            renamed=renamed,
        )
    except (GitError, OSError, ux_facts.FactsError, KeyError, IndexError) as err:
        print(f"ux-changed: {err}", file=sys.stderr)
        return 2
    for line in notes:
        print(f"ux-changed: {line}")
    if failures:
        print(
            f"ux-changed: a changed page got worse on the {card_rubric()['version']} rules that read HTML (factory/audit/ux_changed.py):"
        )
        print("\n".join(f"  {f}" for f in failures))
        return 1
    print(f"ux-changed: changed pages no worse than {base[:12]} on the {card_rubric()['version']} rules that read HTML")
    return 0


if __name__ == "__main__":
    sys.exit(main())
