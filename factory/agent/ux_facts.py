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
import urllib.error
import urllib.parse
import urllib.request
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

REPO = hartlib.root.REPO_ROOT
FACTS = "factory/data/site_facts.csv"
SOURCES = "factory/data/site_sources.csv"
CHECKLIST = "factory/agent/ux_content.toml"
# why: source urls name the site by its public origin; a page measured on another base (a local server) maps to it
SITE = "https://www.hartrailroad.com"
WORKERS = 8
AGENT = "hart-ux-measure"  # why: the visitor agent the page measuring sends (www/scripts/ux_page.py)
# why: the page measuring is the site's own code; the factory runs it as a command and imports none of it
MEASURE = "www/scripts/ux_measure.py"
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


class FactsError(Exception):
    pass


def rubric_for(version: str | None = None) -> dict[str, Any]:
    # why: with no version, the rubric ux_measure.py scores by when none is named
    argv = [sys.executable, MEASURE, "--print-rubric", *(["--rubric", version] if version else [])]
    done = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, check=False)
    if done.returncode:
        raise FactsError(f"{MEASURE}: {(done.stderr.strip().splitlines() or ['no output'])[-1]}")
    rubric: dict[str, Any] = json.loads(done.stdout)
    return rubric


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
            raise FactsError(f"{rel}: {err}") from err
    done = subprocess.run(["git", "-C", str(REPO), "show", f"{commit}:{rel}"], capture_output=True, check=False)
    if done.returncode:
        raise FactsError(f"{rel} at {commit}: {done.stderr.decode('utf-8', 'replace').strip()}")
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
        raise FactsError(f"facts register: {err}") from err
    if not facts:
        raise FactsError(f"{FACTS}: no facts")
    return Register(facts, sources, tuple(q["id"] for q in listed))


def misses(fact: Fact, page: Page | None) -> list[str]:
    if page is None:
        return ["page not read"]
    return [] if fact.text and fact.text in page.text else ["text not on the page"]


def tier_weights(spec: Mapping[str, Any] | None) -> dict[str, float] | None:
    # why: ux-6 weights a fact by its best source's tier (ux_rubric_6.toml); with no tiers (ux-5) a fact counts 1
    tiers = (spec or {}).get("tiers")
    if tiers is None:
        return None
    if not isinstance(tiers, dict) or not tiers:
        raise FactsError(f"facts tiers {tiers!r}: not a table of tiers")
    out: dict[str, float] = {}
    for name, tier in tiers.items():
        w, kinds = (tier.get("weight"), tier.get("kinds")) if isinstance(tier, dict) else (None, None)
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 <= w <= 1:
            raise FactsError(f"facts tier {name!r}: weight {w!r} is not a number from 0 to 1")
        if not isinstance(kinds, list) or not kinds or not all(isinstance(k, str) and k for k in kinds):
            raise FactsError(f"facts tier {name!r}: kinds {kinds!r} is not a list of kind names")
        for k in kinds:
            if k in out:
                raise FactsError(f"facts tier {name!r}: kind {k!r} is in two tiers")
            out[k] = float(w)
    return out


def source_weights(reg: Register, weights: Mapping[str, float]) -> dict[str, float]:
    # why: a kind no tier rates must not score by default; a new kind is rated in a new rubric
    kind = {k: (s.get("kind") or "").strip() for k, s in reg.sources.items()}
    unrated = sorted(f"{k} ({v!r})" for k, v in kind.items() if v not in weights)
    if unrated:
        raise FactsError(f"{SOURCES}: no tier in the rubric for the kind of {', '.join(unrated)}")
    return {k: weights[v] for k, v in kind.items()}


def judge(
    reg: Register, pages: Mapping[str, Page | None], weights: Mapping[str, float] | None = None
) -> dict[str, Any]:
    failing: list[dict[str, str]] = []
    uncited: list[dict[str, str]] = []
    present: dict[str, bool] = {}
    passed = 0
    credit = 0.0
    weight = source_weights(reg, weights) if weights is not None else None
    # why: any source the register names by a url or a title counts (option A of the ux-aa hand-off)
    named = {k for k, s in reg.sources.items() if any((s.get(c) or "").strip() for c in ("url", "title"))}

    # why: a page's citation is reported, not scored (many have no Sources section); a page cites its own url
    def cites(p: str, s: str) -> bool:
        if (page := pages.get(p)) is None or s not in named:
            return True
        url = canon(reg.sources[s].get("url") or "")
        return url in page.cited | {canon(SITE + p)} if url else norm(reg.sources[s]["title"]) in page.cited_text

    for f in reg.facts:
        bad = [(p, why) for p in f.pages for why in misses(f, pages.get(p))]
        present[f.id] = bool(f.pages) and not bad
        bad += [("", f"source {s} not in {SOURCES} with a url or title") for s in f.sources if s not in named]
        bad += [("", "no source")] if not f.sources else []
        bad += [("", "no page")] if not f.pages else []
        passed += not bad
        # why: ux-6: a sourced fact on every named page earns its best source's tier weight; any fault still earns 0
        credit += 0.0 if bad else 1.0 if weight is None else max(weight[s] for s in f.sources)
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
        "content_answered_share": credit / len(reg.facts),
        "facts_credit": round(credit, 4),
        "audience_answered_share": (n - len(asked)) / n if n else 0.0,
        "facts": len(reg.facts),
        "facts_passed": passed,
        "questions": n,
        "questions_passed": n - len(asked),
        "failing_facts": failing,
        "failing_questions": asked,
        "uncited": uncited,
    }


def served(url: str) -> tuple[int, bytes] | None:
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return int(r.status), r.read()
    except urllib.error.HTTPError as err:
        return int(err.code), b""
    except (OSError, urllib.error.URLError, ValueError):
        return None


def fetch(base: str, paths: Iterable[str], workers: int = WORKERS) -> tuple[dict[str, Page | None], dict[str, str]]:
    def one(path: str) -> tuple[Page | None, str]:
        got = None
        for _ in range(2):
            got = served(base.rstrip("/") + path)
            if got is not None and got[0] == 200:
                return read_page(got[1].decode("utf-8", "replace"), path, base), ""
        return None, f"facts: GET answered {got[0] if got else 'nothing'}"

    todo = sorted(set(paths))
    with ThreadPoolExecutor(workers) as pool:
        got = dict(zip(todo, pool.map(one, todo), strict=True))
    return {p: page for p, (page, _) in got.items()}, {p: e for p, (_, e) in got.items() if e}


def measure(
    base: str, commit: str | None = None, workers: int = WORKERS, weights: Mapping[str, float] | None = None
) -> dict[str, Any]:
    reg = load(commit)
    if weights is not None:
        source_weights(reg, weights)  # why: an unrated kind stops the run before any page is read
    pages, errors = fetch(base, {p for f in reg.facts for p in f.pages}, workers)
    return {**judge(reg, pages, weights), "errors": errors}


def credit_text(got: Mapping[str, Any]) -> str:
    # why: under ux-5 the credit equals the count; under ux-6 it is the weighted sum the share is made of
    credit = got.get("facts_credit", got["facts_passed"])
    if credit == got["facts_passed"]:
        return f"{got['facts_passed']} of {got['facts']}"
    return f"{got['facts_passed']} of {got['facts']} (weighted by source tier: {credit:g})"


# why: the share-to-score table the Facts sourced and Value to readers areas used on the Website UX card (now frozen)
SHARE_TABLE = ((0.5, 6.0), (0.75, 8.0), (0.9, 9.0), (1.0, 10.0))


def table_score(share: float) -> float:
    # why: linear between the table's points and on past both ends, held to 0 to 10
    pts = SHARE_TABLE
    (x0, y0), (x1, y1) = next(((a, b) for a, b in zip(pts, pts[1:], strict=False) if share <= b[0]), (pts[-2], pts[-1]))
    return min(max(y0 + (y1 - y0) * (share - x0) / (x1 - x0), 0.0), 10.0)


def card_areas(got: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for key, (name, measure_key) in AREAS.items():
        share = got[measure_key]
        counted = credit_text(got) if key == "facts" else f"{got['questions_passed']} of {got['questions']}"
        what = "facts sourced and on every page" if key == "facts" else "questions with every fact present"
        out.append(
            {
                "key": key,
                "area": name,
                "score": round(table_score(share), 2),
                "share": round(100 * share, 2),
                "measured": f"{counted} {what} ({FACTS})",
            }
        )
    return out


def report(got: Mapping[str, Any]) -> list[str]:
    out = [
        f"Facts sourced: {credit_text(got)} ({got['content_answered_share']:.3f})",
        f"Value to readers: {got['questions_passed']} of {got['questions']} ({got['audience_answered_share']:.3f})",
        f"Uncited on a page (not scored): {len({u['id'] for u in got['uncited']})} facts, {len(got['uncited'])} citations",
    ]
    out += [f"fact {f['id']}: {f['page'] or '-'}: {f['why']}" for f in got["failing_facts"]]
    out += [f"question {q['id']}: {q['why']}" for q in got["failing_questions"]]
    return out + [f"not read: {p}: {e}" for p, e in got.get("errors", {}).items()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Facts sourced and Value to readers from the facts register, as a rubric's facts pass scores them"
    )
    ap.add_argument("--rubric", help="score as this rubric's facts pass (default: ux_measure.py's default rubric)")
    ap.add_argument("--base", default=SITE, help=f"site to read (default {SITE})")
    ap.add_argument("--commit", help="read the register from this commit (default: the files on disk)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        rubric = rubric_for(a.rubric)
        if "facts" not in rubric:
            raise FactsError(f"rubric {rubric['version']} has no facts pass")
        got = measure(a.base, a.commit, weights=tier_weights(rubric["facts"]))
    except FactsError as err:
        print(f"ux_facts: {err}", file=sys.stderr)
        return 1
    print(json.dumps(got, indent=1) if a.json else "\n".join(report(got)))
    return 2 if got["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
