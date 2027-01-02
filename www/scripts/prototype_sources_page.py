# why: the list on library/prototype-sources.html is built from the repo's own data (ADR-036): this gathers and orders
# why: it, and astro/src/pages/library/prototype-sources.astro lays it out. prototype_sources_words.json holds only
# why: plain wording: a source it does not name shows its own text
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import prototype_sources_data as data  # noqa: E402

WORDS = Path(__file__).with_name("prototype_sources_words.json")
MORE, OTHER = "more-sites", "other-credits"
SUBJECTS = {
    "pittsburgh-ohio-valley": "railway",
    "voices-of-the-pov": "crews",
    "neville-industry-history": "plants",
    "pohc-line-industries": "line",
    "chartiers-valley-railroads": "valley",
    "kirwan-heights": "line",
    "coke-making-in-beehive-ovens": "plants",
    "pcc-pig-iron-1951": "plants",
    "coraopolis-record-opinion": "trolleys",
}
# a record with pictures also takes the subjects of their album tags
TAG_SUBJECTS = {
    "pittsburgh-ohio-valley": "railway",
    "pc-y": "valley",
    "chartiers-valley": "valley",
    "flannery-bolt": "line",
    "mckees-rocks": "line",
    "shenango": "plants",
    "pittsburgh-coke-chemical": "plants",
    "streetcar": "trolleys",
}
PLANT_POST = re.compile(r"Shenango|Stucki|furnace|coke|plant|pig iron|ladle|\bore\b|industry|Steel & Wire", re.I)
PLANS, PICTURES, LOOSE = "Track maps, timetables and station lists", "Photos, ads and drawings", "Other citations"
KINDS = {"ad": "Ad", "document": "Document", "graphic": "Illustration", "map": "Map", "clipping": "Clipping"}
MONTHS = "January February March April May June July August September October November December".split()
NUMBERS = ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")


class PageError(Exception):
    pass


class Place(TypedDict, total=False):
    name: str
    group: str
    description: str


class Words(TypedDict):
    groups: dict[str, str]
    articles: dict[str, dict[str, str]]
    sections: dict[str, str]
    blogNote: str
    offlineNote: str
    places: dict[str, Place]
    links: dict[str, dict[str, str]]
    citations: dict[str, dict[str, str]]
    credits: dict[str, str]
    photos: dict[str, dict[str, str]]


def load_words(path: Path = WORDS) -> Words:
    return json.loads(path.read_text(encoding="utf-8"))


def plain_date(value: str) -> str:
    if m := re.fullmatch(r"(\d{4})-(\d\d)(?:-(\d\d))?", value):
        return (f"{int(m[3])} " if m[3] else "") + f"{MONTHS[int(m[2]) - 1]} {m[1]}"
    return value.replace("c. ", "About ", 1)


class Renderer:
    def __init__(self, sources: data.Sources, words: Words) -> None:
        self.sources, self.words = sources, words
        self.links = {data.key(u): w for u, w in words["links"].items()}
        self.order = {k: n for n, k in enumerate(self.links)}
        self.missing: dict[str, None] = {}  # what has no plain wording yet, in the order met

    def article(self, article: data.Article) -> tuple[str, str]:
        """(short name, full name)."""
        words = self.words["articles"].get(article.id, {})
        return words.get("short") or article.title, words.get("title") or article.title

    def picture(self, photo: data.Photo, record: data.Record, title: str, later: set[str]) -> dict:
        """A link to the album picture; a credit shared with a `later` picture is left to the last one."""
        words = self.words["photos"].get(photo.id, {})
        if not words:
            self.missing[photo.id] = None
        video = urlsplit(photo.url).hostname in ("youtube.com", "www.youtube.com")
        name = words.get("title") or photo.title.removesuffix(" (video still)")
        compact = video or bool(words.get("sameAsLink")) or (bool(record.urls) and name == title)
        label, spoken = (
            ("View in the album", f"View in the album · {name}") if compact else (name, f"{name} · Photo album")
        )
        still = video and photo.title.endswith("(video still)")
        when = words.get("date") or plain_date(photo.date)
        kind = words.get("kind") or ("Video still" if still else KINDS.get(photo.kind, "Photo"))
        credits = []
        if not video and photo.credit and photo.credit not in later:
            shown = self.words["credits"].get(photo.credit)
            if shown is None:
                self.missing[photo.credit] = None
                doubt = {"likely": "Likely source · ", "none": "Source unconfirmed · "}.get(photo.confidence, "")
                shown = doubt + photo.credit
            credits.append(shown)
        if note := words.get("note"):
            credits.append(note)
        return {
            "href": f"../photos/index.html#historical/{photo.id}",
            "spoken": spoken,
            "label": label,
            "data": kind + (" · " + when if when else ""),
            "credits": credits,
        }

    def uses(self, record: data.Record) -> list[list[dict]]:
        """For each article, its links to where it uses the source."""
        out = []
        for article in record.articles(self.sources.articles):
            short, full = self.article(article)
            inline = [x for x in record.links if x.article.id == article.id and not x.cited]
            sections = {x.section_id: x.section for x in inline if x.section_id}
            if sections:
                names = [self.words["sections"].get(s, s) for s in sections.values()]
                names[0] = names[0] if names[0].startswith(short) else f"{short} · {names[0]}"
                targets = list(zip(sections, names))
            else:
                targets = [("main" if inline or not article.has_sources else "sources", short)]
            out.append([{"href": f"../{article.href}#{a}", "title": full, "name": name} for a, name in targets])
        return out

    def title(self, record: data.Record) -> str:
        """The plain wording of a linked source, else its own words."""
        if title := self.links.get(record.key, {}).get("title"):
            return title
        self.missing[record.url()] = None
        labels = [x.label for x in record.links if len(x.label) > 8 and not re.match(r"https?:|p\.\s?\d", x.label)]
        labels += [p.title for p in record.photos] + [c.text for c in record.citations]
        owners = " · ".join(dict.fromkeys(r.owner_name for r in record.industries))
        return next(iter(labels), owners or record.host())

    def subjects(self, record: data.Record) -> list[str]:
        articles = record.articles(self.sources.articles)
        tags = [SUBJECTS[a.id] for a in articles if a.id in SUBJECTS]
        if record.industries:
            tags += ["line" if r.industry_id == "stucki" else "plants" for r in record.industries] + ["industry"]
        if record.photos:
            tags.append("album")
        tags += [TAG_SUBJECTS[t] for p in record.photos for t in p.tags if t in TAG_SUBJECTS]
        title = self.links.get(record.key, {}).get("title", "")
        if "Shenango" in title or (record.host() == data.BLOG and PLANT_POST.search(title)):
            tags.append("plants")
        if not record.urls:
            tags.append("offline")
        return list(dict.fromkeys(tags))

    def index(self, record: data.Record, extra: list[str]) -> str:
        words = [a.title for a in record.articles(self.sources.articles)]
        words += [c.text for c in record.citations]
        for x in record.links:
            words += [x.section, x.label, re.sub(r"p\.\d+", "", x.context)]
        for p in record.photos:
            words += [p.title, p.date, p.credit]
        words += [r.owner_name for r in record.industries] + extra
        return " ".join(dict.fromkeys(w for w in words if w))

    def record(self, record: data.Record, heading: str = "", place: tuple[str, ...] = ()) -> dict:
        words = self.links.get(record.key, {})
        link, citation, title = None, None, ""
        extra = [*place, words.get("topic", "")]
        if record.urls:
            title = self.title(record)
            if record.host() == "youtube.com" and (at := re.search(r"[?&]t=(\d+)", record.url())):
                title = f"{int(at[1]) // 60}:{int(at[1]) % 60:02} · {title}"
            owners = words.get("owners", "")
            if not words and record.industries:
                owners = " · ".join(dict.fromkeys(r.owner_name for r in record.industries))
            link = {"href": record.url(), "title": title, "note": words.get("note", ""), "owners": owners}
            if record.host() == "sec.gov":
                extra.append("SEC EDGAR")
        elif record.citations:
            first = record.citations[0]
            known = self.words["citations"].get(first.text, {})
            if not known:
                self.missing[first.text] = None
            citation = {
                "name": known.get("title") or first.text,
                "href": next((c.local for c in record.citations if c.local), ""),
                "note": known.get("note", ""),
            }
            extra.append(known.get("group", LOOSE))
        pictures = [
            self.picture(p, record, words.get("title", ""), {q.credit for q in record.photos[n + 1 :]})
            for n, p in enumerate(record.photos)
        ]
        folded = ""
        if len(record.photos) > 1 and record.key == data.key("https://www.tumblr.com/pittsburghohiovalleyrailroad"):
            count = len(record.photos)
            many = NUMBERS[count - 1] if count <= len(NUMBERS) else str(count)
            folded = f"{many} items from the photo album"
        return {
            "subject": " ".join(self.subjects(record)),
            "index": self.index(record, extra),
            "heading": heading,
            "link": link,
            "citation": citation,
            "uses": self.uses(record),
            "pictures": pictures,
            "folded": folded,
        }

    def fold(
        self,
        title: str,
        records: list[dict],
        count: int,
        unit: str,
        kind: str = "topic",
        more: str = "",
        host: str = "",
        editorial: str = "",
        folds: tuple[dict, ...] = (),
    ) -> dict:
        return {
            "kind": kind,
            "title": title,
            "more": more,
            "host": host,
            "editorial": editorial,
            "records": records,
            "folds": list(folds),
            "unit": unit,
            "amount": f"{count} {unit if count != 1 else unit[:-1]}",
        }

    def topic(self, record: data.Record) -> str:
        if record.host() == "youtube.com":
            stills = [p.credit.removesuffix(" (video still)") for p in record.photos]
            return self.words["credits"].get(stills[0], stills[0]) if stills else "Other videos"
        if record.host() == data.BLOG and record.key != data.key("https://www.tumblr.com/pittsburghohiovalleyrailroad"):
            return self.links.get(record.key, {}).get("topic", "Other posts")
        return ""

    def place(self, host: str, records: list[data.Record]) -> dict:
        """{"fold": ...}, or {"host", "record"} for a site with one source."""
        words = self.words["places"].get(host, {})
        if not words:
            self.missing[host] = None
        name = words.get("name") or host
        about = words.get("description", "")
        context = (name, about, self.words["groups"].get(words.get("group", ""), ""))
        # the first group's places always fold, so each shows its description
        if len(records) == 1 and words.get("group") != next(iter(self.words["groups"])):
            return {"host": host, "record": self.record(records[0], name, context)}
        if not about:
            self.missing[f"{host} description"] = None
            about = self.title(records[0])
        videos = host == "youtube.com"
        topics: dict[str, list[dict]] = {}
        for r in records:
            topics.setdefault(self.topic(r), []).append(self.record(r, place=context))
        editorial = self.words["blogNote"] if host == data.BLOG else ""
        direct = topics.pop("", [])
        unit = "video links" if videos else "posts"
        folds = tuple(self.fold(t, rows, len(rows), unit) for t, rows in topics.items())
        unit = "video links" if videos else "links"
        return {"fold": self.fold(name, direct, len(records), unit, "place", about, host, editorial, folds)}

    def offline_order(self, record: data.Record) -> tuple[int, int]:
        """Citations, then pictures, each in the order of their words; unworded ones last."""
        kind, name, table = (
            (0, record.citations[0].text, self.words["citations"])
            if record.citations
            else (1, record.photos[0].id, self.words["photos"])
        )
        return kind, list(table).index(name) if name in table else len(table)

    def render(self) -> list[dict]:
        """The groups of the list, each with its places; the group menu is their ids and titles."""
        linked = sorted(
            (r for r in self.sources.records if r.urls), key=lambda r: self.order.get(r.key, len(self.order))
        )
        hosts: dict[str, list[data.Record]] = {h: [] for h in self.words["places"]}
        for record in linked:
            hosts.setdefault(record.host(), []).append(record)
        titles = {**self.words["groups"], MORE: "Other websites"}
        groups: dict[str, list[dict]] = {g: [] for g in titles}
        for host, records in hosts.items():
            if records:
                group = self.words["places"].get(host, {}).get("group", MORE)
                groups[group if group in groups else MORE].append(self.place(host, records))
        offline: dict[str, list[dict]] = {}
        for record in sorted((r for r in self.sources.records if not r.urls), key=self.offline_order):
            if record.citations:
                fold = self.words["citations"].get(record.citations[0].text, {}).get("group", LOOSE)
            else:
                fold = PLANS if record.photos[0].kind in ("map", "document") else PICTURES
            offline.setdefault(fold, []).append(self.record(record))
        titles[OTHER] = "Sources without outside links"
        groups[OTHER] = [
            {"fold": self.fold(name, rows, len(rows), "sources", "place")} for name, rows in offline.items()
        ]
        return [
            {
                "id": g,
                "title": titles[g],
                "editorial": self.words["offlineNote"] if g == OTHER else "",
                "places": places,
            }
            for g, places in groups.items()
            if places or g == OTHER
        ]


def unworded(missing: list[str], limit: int = 12) -> str:
    names = [m if len(m) <= 80 else m[:77] + "..." for m in missing[:limit]]
    more = f" and {len(missing) - limit} more" if len(missing) > limit else ""
    return f"History sources: {len(missing)} with no plain wording yet: {'; '.join(names)}{more}"


def view() -> str:
    """The list as JSON, for the page; what lacks plain wording is printed."""
    words = load_words()
    renderer = Renderer(data.collect(words["citations"]), words)
    groups = renderer.render()
    if renderer.missing:
        print(unworded(list(renderer.missing)))
    return json.dumps({"groups": groups}, ensure_ascii=False)
