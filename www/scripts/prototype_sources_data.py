"""The sources behind the Prototype history articles and photos, one record per address or citation: read from the
library articles of data/articles.json, the curated pictures of data/archive.json and the verified rows of
industry_history.csv."""

from __future__ import annotations

import html
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations  # noqa: E402

WWW = hartlib.root.REPO_ROOT / "www"
BLOG = "tumblr.com"


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    href: str
    has_sources: bool


@dataclass(frozen=True)
class Link:
    """One link of an article: in its text (with the section it sits in) or in its Sources list (cited)."""

    url: str
    label: str
    article: Article
    section_id: str = ""
    section: str = ""
    context: str = ""
    cited: bool = False


@dataclass(frozen=True)
class Citation:
    """One entry of a Sources list; `local` is its link to a page of the site."""

    text: str
    article: Article
    urls: tuple[str, ...]
    local: str = ""


@dataclass(frozen=True)
class Photo:
    id: str
    title: str
    kind: str
    date: str
    credit: str
    confidence: str
    url: str
    tags: tuple[str, ...]


@dataclass
class Record:
    """One source: an address (key) or, with no address, a citation or a picture."""

    key: str = ""
    urls: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    photos: list[Photo] = field(default_factory=list)
    industries: list[operations.IndustryHistory] = field(default_factory=list)

    def url(self) -> str:
        return min(self.urls, key=lambda u: (u.removeprefix("https:") != self.key, not u.startswith("https:")))

    def host(self) -> str:
        name = urlsplit("https:" + self.key).netloc.removeprefix("www.")
        return name.removeprefix("pittsburghohiovalleyrailroad.")

    def articles(self, order: list[Article]) -> list[Article]:
        """The articles using it: those that list it under Sources first, then those that link it in their text."""
        cited = {x.article.id for x in self.citations}
        used = cited | {x.article.id for x in self.links}
        return sorted((a for a in order if a.id in used), key=lambda a: a.id not in cited)


def key(url: str) -> str:
    """The address without its scheme; the blog's three spellings of one page are one."""
    url = re.sub(
        r"^https?://pittsburghohiovalleyrailroad\.tumblr\.com(/post)?(?=/\d+$|/?$)",
        "https://www.tumblr.com/pittsburghohiovalleyrailroad",
        url,
    )
    return re.sub(r"^https?:", "", url).rstrip("/")


def text(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", markup))).strip()


_ANCHOR = re.compile(r'<a [^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', re.S)
_BLOCK = re.compile(
    r"<h[23]([^>]*)>(.*?)</h[23]>|<(p|li|tr|blockquote|figcaption|dd|cite|footer)\b[^>]*>(.*?)</\3>", re.S
)


def _source(href: str) -> str:
    """A page's source, "" when there is none: the file in www/, else the Astro page that publishes it."""
    for path in (WWW / href, WWW / "astro/src/pages" / Path(href).with_suffix(".astro")):
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return ""


def _local(entry: str, href: str) -> str:
    """The entry's link to another article, sent to its scan or its Sources list."""
    found = re.search(r'href="([\w-]+\.html)"', entry)
    if not found:
        return ""
    page = _source((Path(href).parent / found[1]).as_posix())
    anchor = next((f"#{a}" for a in ("scan", "sources") if f'id="{a}"' in page), "")
    return f"../library/{found[1]}{anchor}"


def read_article(item: dict[str, str], page: str) -> tuple[list[Link], list[Citation]]:
    main = re.search(r"<main.*?</main>", page, re.S)
    body, *rest = re.split(r'<h2 id="sources"[^>]*>', main[0] if main else page)
    article = Article(item["id"], item["title"], item["href"], bool(rest))
    citations, links = [], []
    for entry in re.findall(r"<li[^>]*>(.*?)</li>", "".join(rest), re.S):
        found = _ANCHOR.findall(entry)
        plain = text(re.sub(r"<a [^>]*>\s*https?://.*?</a>", "", entry))
        urls = tuple(html.unescape(u) for u, _ in found)
        citations.append(Citation(plain, article, urls, _local(entry, article.href)))
        links += [Link(html.unescape(u), text(t), article, cited=True) for u, t in found]
    section_id = section = ""
    for block in _BLOCK.finditer(body):
        if block[3] is None:
            if found_id := re.search(r'id="([^"]*)"', block[1]):
                section_id = found_id[1]
            section = text(re.sub(r'<span class="role">.*?</span>', "", block[2]))
            continue
        context = text(re.sub(r"</t[dh]>", " | ", block[4]))[:260]
        for url, label in _ANCHOR.findall(block[4]):
            links.append(Link(html.unescape(url), text(label), article, section_id, section, context))
    seen = {x.url for x in links}
    # why: a link outside a paragraph, list item or table row still belongs on the page
    links += [
        Link(html.unescape(u), text(t), article) for u, t in _ANCHOR.findall(body) if html.unescape(u) not in seen
    ]
    return links, citations


def read_photos(path: Path) -> list[Photo]:
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return [
        Photo(
            i["id"],
            i["title"],
            i.get("kind", "photo"),
            i.get("date", ""),
            i.get("credit", ""),
            i.get("credit_confidence", "none"),
            i.get("source_url", ""),
            tuple(i.get("tags", ())),
        )
        for i in items
        if i["bucket"] == "curated"
    ]


def industry_rows() -> list[operations.IndustryHistory]:
    return [r for rows in operations.read_industry_history().values() for r in rows if r.verified == "yes"]


@dataclass
class Sources:
    articles: list[Article]
    records: list[Record]


def gather(
    articles: list[tuple[list[Link], list[Citation], Article]],
    photos: list[Photo],
    industries: list[operations.IndustryHistory],
    words_citations: dict[str, dict[str, str]],
) -> Sources:
    """One record per address; a citation with no address joins the record its words name, or the citation with
    the same words."""
    records: dict[str, Record] = {}

    def at(url: str) -> Record:
        record = records.setdefault(key(url), Record(key(url)))
        if url not in record.urls:
            record.urls.append(url)
        return record

    unlinked: list[Citation] = []
    for links, citations, _ in articles:
        for link in links:
            at(link.url).links.append(link)
        for citation in citations:
            for url in citation.urls:
                at(url).citations.append(citation)
            if not citation.urls:
                unlinked.append(citation)
    for photo in photos:
        if photo.url:
            at(photo.url).photos.append(photo)
    for row in industries:
        for url in re.findall(r"https?://[^;\s]+", row.source):
            at(url).industries.append(row)
    offline: dict[tuple[str, str], Record] = {}
    for citation in unlinked:
        words = words_citations.get(citation.text, {})
        if (url := words.get("withUrl", "")) and key(url) in records:
            records[key(url)].citations.append(citation)
            continue
        group = (words.get("title", citation.text), words.get("note", ""))
        offline.setdefault(group, Record()).citations.append(citation)
    loose = {p.id: p for p in photos if not p.url or key(p.url) not in records}
    for record in offline.values():
        for citation in record.citations:
            if photo := loose.pop(words_citations.get(citation.text, {}).get("photo", ""), None):
                record.photos.append(photo)
    return Sources(
        [a for _, _, a in articles],
        [*records.values(), *offline.values(), *(Record(photos=[p]) for p in loose.values())],
    )


def collect(words_citations: dict[str, dict[str, str]]) -> Sources:
    read = []
    for item in json.loads((WWW / "data/articles.json").read_text(encoding="utf-8"))["items"]:
        if item["href"].startswith("library/") and item["id"] != "prototype-sources":  # why: the page this fills
            page = _source(item["href"])
            if not page:
                raise FileNotFoundError(f"no source for {item['href']} (data/articles.json)")
            links, citations = read_article(item, page)
            article = Article(item["id"], item["title"], item["href"], 'id="sources"' in page)
            read.append((links, citations, article))
    return gather(read, read_photos(WWW / "data/archive.json"), industry_rows(), words_citations)
