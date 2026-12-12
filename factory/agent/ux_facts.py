#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import subprocess
import sys
import tomllib
import unicodedata
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ux_page_cache  # noqa: E402
from ux_page import UxError  # noqa: E402

REPO = hartlib.root.REPO_ROOT
FACTS = "docs/data/site_facts.csv"
SOURCES = "docs/data/site_sources.csv"
CHECKLIST = "factory/agent/ux_content.toml"
# why: source urls name the site by its public origin; a page measured on another base (a local server) maps to it
SITE = "https://www.hartrailroad.com"
WORKERS = 8
# why: a ux-measure result names an area by key; the v2 card scores it by its share's table (report_cards_v2.toml)
AREAS = {"facts": ("Facts sourced", "content_answered_share"), "value": ("Value to readers", "audience_answered_share")}
# why: one spelling for each dash, quote and space, on the page and in the register alike
FOLD = {
    **dict.fromkeys(map(ord, "‐‑‒–—―−"), "-"),
    **dict.fromkeys(map(ord, "‘’‚‛′"), "'"),
    **dict.fromkeys(map(ord, "“”„‟″"), '"'),
    **dict.fromkeys(map(ord, "­​‌‍⁠﻿"), None),
}
INLINE = frozenset(
    "a abbr b bdi bdo cite code data dfn em i kbd mark q s samp small span strong sub sup time u var".split()
)
UNSEEN = frozenset({"head", "title", "script", "style", "template", "noscript"})
CHROME = frozenset({"nav", "header", "footer"})
HEADING = re.compile(r"h([1-6])")


def norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", html.unescape(text)).translate(FOLD).split())


def ids(cell: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in cell.split(";") if x.strip())


def canon(url: str) -> str:
    # why: http and https, a trailing slash, index.html and a fragment name the same source
    got = urllib.parse.urlsplit(url.strip())
    path = urllib.parse.unquote(got.path).removesuffix("index.html").rstrip("/")
    return f"{got.netloc.lower()}{path}" + (f"?{got.query}" if got.query else "")


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    pages: tuple[str, ...]
    question: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Register:
    facts: tuple[Fact, ...]
    sources: Mapping[str, Mapping[str, str]]
    questions: tuple[str, ...]


@dataclass(frozen=True)
class Page:
    text: str
    cited: frozenset[str]
    cited_text: str


class Reader(HTMLParser):
    def __init__(self, url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.url = url
        self.unseen = self.chrome = 0
        self.parts: list[str] = []
        self.links: list[str] = []
        self.heading: tuple[int, str, list[str]] | None = None
        self.level: int | None = None
        self.found = False
        self.src_parts: list[str] = []
        self.src_links: list[str] = []

    @property
    def citing(self) -> bool:
        # why: a footer or nav after the Sources list is site chrome, not a citation
        return self.level is not None and not self.chrome

    def space(self) -> None:
        self.parts.append(" ")
        if self.citing:
            self.src_parts.append(" ")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag in UNSEEN:
            self.unseen += 1
            return
        self.chrome += tag in CHROME
        if tag not in INLINE:
            self.space()
        if m := HEADING.fullmatch(tag):
            if self.level is not None and int(m.group(1)) <= self.level:
                self.level = None
            self.heading = (int(m.group(1)), a.get("id", ""), [])
        if tag == "a" and a.get("href") and not self.unseen:
            href = urllib.parse.urljoin(self.url, a["href"])
            if not self.chrome:
                self.links.append(href)
            if self.citing:
                self.src_links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag in UNSEEN:
            self.unseen = max(0, self.unseen - 1)
            return
        if tag in CHROME:
            self.chrome = max(0, self.chrome - 1)
        if tag not in INLINE:
            self.space()
        if self.heading and tag == f"h{self.heading[0]}":
            level, hid, words = self.heading
            if hid.lower() == "sources" or norm("".join(words)).lower().startswith("sources"):
                self.level, self.found = level, True
            self.heading = None

    def handle_data(self, data: str) -> None:
        if self.unseen:
            return
        self.parts.append(data)
        if self.heading:
            self.heading[2].append(data)
        if self.citing:
            self.src_parts.append(data)


def read_page(text: str, path: str, base: str = SITE) -> Page:
    # why: the Sources section is what a page cites; a page with none cites what its own text links and names
    r = Reader(base.rstrip("/") + path)
    r.feed(text)
    r.close()
    links = r.src_links if r.found else r.links
    here = canon(base)
    cited = {
        SITE.split("//")[1] + canon(u).removeprefix(here) if canon(u).startswith(here) else canon(u) for u in links
    }
    whole = norm("".join(r.parts))
    return Page(whole, frozenset(cited), norm("".join(r.src_parts)) if r.found else whole)


def at(commit: str | None, rel: str) -> str:
    if commit is None:
        try:
            return (REPO / rel).read_text(encoding="utf-8")
        except OSError as err:
            raise UxError(f"{rel}: {err}") from err
    done = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{rel}"], capture_output=True, check=False)
    if done.returncode:
        raise UxError(f"{rel} at {commit}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8")


def load(commit: str | None = None, read: Callable[[str | None, str], str] = at) -> Register:
    try:
        rows = list(csv.DictReader(io.StringIO(read(commit, FACTS))))
        facts = tuple(
            Fact(r["id"], norm(r["text"]), ids(r["pages"]), r.get("question") or "", ids(r["source"])) for r in rows
        )
        sources = {r["id"]: r for r in csv.DictReader(io.StringIO(read(commit, SOURCES)))}
        listed = tomllib.loads(read(commit, CHECKLIST)).get("question", [])
    except (KeyError, TypeError, ValueError) as err:
        raise UxError(f"facts register: {err}") from err
    if not facts:
        raise UxError(f"{FACTS}: no facts")
    return Register(facts, sources, tuple(q["id"] for q in listed))


def carries(page: Page, path: str, source: Mapping[str, str]) -> bool:
    url = (source.get("url") or "").strip()
    if not url:
        return norm(source.get("title", "")) in page.cited_text
    # why: a page that is its own record (the build page for the build's sizes) carries itself
    return canon(url) in (page.cited | {canon(SITE + path)})


def misses(fact: Fact, page: Page | None) -> list[str]:
    if page is None:
        return ["page not read"]
    return [] if fact.text and fact.text in page.text else ["text not on the page"]


def judge(reg: Register, pages: Mapping[str, Page | None]) -> dict[str, Any]:
    failing: list[dict[str, str]] = []
    uncited: list[dict[str, str]] = []
    present: dict[str, bool] = {}
    passed = 0
    # why: any source the register names by a url or a title counts (option A of the ux-aa hand-off)
    named = {k for k, s in reg.sources.items() if any((s.get(c) or "").strip() for c in ("url", "title"))}

    # why: a page's own citation is reported, not scored; many named pages have no Sources section
    def cites(p: str, s: str) -> bool:
        return (page := pages.get(p)) is None or s not in named or carries(page, p, reg.sources[s])

    for f in reg.facts:
        bad = [(p, why) for p in f.pages for why in misses(f, pages.get(p))]
        present[f.id] = bool(f.pages) and not bad
        bad += [("", f"source {s} not in {SOURCES} with a url or title") for s in f.sources if s not in named]
        bad += [("", "no source")] if not f.sources else []
        bad += [("", "no page")] if not f.pages else []
        passed += not bad
        failing += [{"id": f.id, "page": p, "why": why} for p, why in bad]
        uncited += [{"id": f.id, "page": p, "source": s} for p in f.pages for s in f.sources if not cites(p, s)]
    asked: list[dict[str, str]] = []
    for q in reg.questions:
        mine = [f.id for f in reg.facts if f.question == q]
        gone = [i for i in mine if not present[i]]
        if not mine or gone:
            asked.append(
                {"id": q, "why": f"facts not present: {', '.join(gone)}" if mine else "no fact in the register"}
            )
    n = len(reg.questions)
    return {
        "content_answered_share": passed / len(reg.facts),
        "audience_answered_share": (n - len(asked)) / n if n else 0.0,
        "facts": len(reg.facts),
        "facts_passed": passed,
        "questions": n,
        "questions_passed": n - len(asked),
        "failing_facts": failing,
        "failing_questions": asked,
        "uncited": uncited,
    }


def fetch(base: str, paths: Iterable[str], workers: int = WORKERS) -> tuple[dict[str, Page | None], dict[str, str]]:
    def one(path: str) -> tuple[Page | None, str]:
        got = None
        for _ in range(2):
            got = ux_page_cache.served(base.rstrip("/") + path)
            if got is not None and got[0] == 200:
                return read_page(got[1].decode("utf-8", "replace"), path, base), ""
        return None, f"facts: GET answered {got[0] if got else 'nothing'}"

    todo = sorted(set(paths))
    with ThreadPoolExecutor(workers) as pool:
        got = dict(zip(todo, pool.map(one, todo), strict=True))
    return {p: page for p, (page, _) in got.items()}, {p: e for p, (_, e) in got.items() if e}


def measure(base: str, commit: str | None = None, workers: int = WORKERS) -> dict[str, Any]:
    reg = load(commit)
    pages, errors = fetch(base, {p for f in reg.facts for p in f.pages}, workers)
    return {**judge(reg, pages), "errors": errors}


def card_areas(got: Mapping[str, Any]) -> list[dict[str, Any]]:
    # why: each area scores as the v2 card's own table scores its share, so the rescore copies the card's number
    import report_cards_v2 as v2  # noqa: PLC0415  # why: report_cards_v2 imports ux_measure, which imports this module

    ux = v2.load()[0]["ux"]
    out = []
    for key, (name, measure_key) in AREAS.items():
        share = got[measure_key]
        done, total = (
            (got["facts_passed"], got["facts"]) if key == "facts" else (got["questions_passed"], got["questions"])
        )
        what = "facts sourced and on every page" if key == "facts" else "questions with every fact present"
        out.append(
            {
                "key": key,
                "area": name,
                "score": round(v2.table_score(share, ux[name][measure_key]), 2),
                "share": round(100 * share, 2),
                "measured": f"{done} of {total} {what} ({FACTS})",
            }
        )
    return out


def report(got: Mapping[str, Any]) -> list[str]:
    out = [
        f"Facts sourced: {got['facts_passed']} of {got['facts']} ({got['content_answered_share']:.3f})",
        f"Value to readers: {got['questions_passed']} of {got['questions']} ({got['audience_answered_share']:.3f})",
        f"Uncited on a page (not scored): {len({u['id'] for u in got['uncited']})} facts, {len(got['uncited'])} citations",
    ]
    out += [f"fact {f['id']}: {f['page'] or '-'}: {f['why']}" for f in got["failing_facts"]]
    out += [f"question {q['id']}: {q['why']}" for q in got["failing_questions"]]
    return out + [f"not read: {p}: {e}" for p, e in got.get("errors", {}).items()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Facts sourced and Value to readers from the facts register, as rubric ux-5 scores them"
    )
    ap.add_argument("--base", default=SITE, help=f"site to read (default {SITE})")
    ap.add_argument("--commit", help="read the register from this commit (default: the files on disk)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        got = measure(a.base, a.commit)
    except UxError as err:
        print(f"ux_facts: {err}", file=sys.stderr)
        return 1
    print(json.dumps(got, indent=1) if a.json else "\n".join(report(got)))
    return 2 if got["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
