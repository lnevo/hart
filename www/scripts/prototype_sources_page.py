# why: library/prototype-sources.html is committed as its frame; the build fills the list from the repo's own data
# why: (ADR-036). prototype_sources_words.json holds only plain wording: a source it does not name shows its own text
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple, TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import prototype_sources_data as data  # noqa: E402

PAGE_REL = Path("library/prototype-sources.html")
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
ARROW = '<span aria-hidden="true">&nbsp;↗</span><span class="sr-only"> (Other site)</span>'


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


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def plain_date(value: str) -> str:
    if m := re.fullmatch(r"(\d{4})-(\d\d)(?:-(\d\d))?", value):
        return (f"{int(m[3])} " if m[3] else "") + f"{MONTHS[int(m[2]) - 1]} {m[1]}"
    return value.replace("c. ", "About ", 1)


class Row(NamedTuple):
    """A rendered record, with what places it: its title (for order), topic and offline fold."""

    markup: str
    topic: str = ""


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

    def picture(self, photo: data.Photo, record: data.Record, title: str, later: set[str]) -> str:
        """A link to the album picture; a credit shared with a `later` picture is left to the last one."""
        words = self.words["photos"].get(photo.id, {})
        if not words:
            self.missing[photo.id] = None
        video = "youtube.com" in photo.url
        name = words.get("title") or photo.title.removesuffix(" (video still)")
        compact = video or bool(words.get("sameAsLink")) or (bool(record.urls) and name == title)
        label, spoken = (
            ("View in the album", f"View in the album · {name}") if compact else (name, f"{name} · Photo album")
        )
        still = video and photo.title.endswith("(video still)")
        when = words.get("date") or plain_date(photo.date)
        kind = words.get("kind") or ("Video still" if still else KINDS.get(photo.kind, "Photo"))
        credit = ""
        if not video and photo.credit and photo.credit not in later:
            shown = self.words["credits"].get(photo.credit)
            if shown is None:
                self.missing[photo.credit] = None
                doubt = {"likely": "Likely source · ", "none": "Source unconfirmed · "}.get(photo.confidence, "")
                shown = doubt + photo.credit
            credit = f'<span class="credit">{esc(shown)}</span>'
        if note := words.get("note"):
            credit += f'<span class="credit">{esc(note)}</span>'
        return (
            f'<div class="image-ref"><a href="../photos/index.html#historical/{esc(photo.id)}" '
            f'aria-label="{esc(spoken)}">{esc(label)}</a> <span class="image-data">'
            f"{esc(kind + (' · ' + when if when else ''))}</span>{credit}</div>"
        )

    def uses(self, record: data.Record) -> str:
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
            anchors = "".join(
                f'<a href="../{esc(article.href)}#{esc(anchor)}" title="{esc(full)}">{esc(name)}</a>'
                for anchor, name in targets
            )
            out.append(f'<div class="uses">{anchors}</div>')
        return "".join(out)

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

    def record(self, record: data.Record, heading: str = "", place: tuple[str, ...] = ()) -> str:
        words = self.links.get(record.key, {})
        item, title = [], ""
        if heading:
            item.append(f"<h3>{esc(heading)}</h3>")
        extra = [*place, words.get("topic", "")]
        if record.urls:
            title = self.title(record)
            if record.host() == "youtube.com" and (at := re.search(r"[?&]t=(\d+)", record.url())):
                title = f"{int(at[1]) // 60}:{int(at[1]) % 60:02} · {title}"
            item.append(f'<a class="original" href="{esc(record.url())}">{esc(title)}{ARROW}</a>')
            if note := words.get("note"):
                item.append(f'<p class="lookup">{esc(note)}</p>')
            owners = words.get("owners", "")
            if not words and record.industries:
                owners = " · ".join(dict.fromkeys(r.owner_name for r in record.industries))
            if owners:
                item.append(f'<p class="owners">{esc(owners)}</p>')
            if record.host() == "sec.gov":
                extra.append("SEC EDGAR")
        elif record.citations:
            first = record.citations[0]
            known = self.words["citations"].get(first.text, {})
            if not known:
                self.missing[first.text] = None
            name = esc(known.get("title") or first.text)
            local = next((c.local for c in record.citations if c.local), "")
            item.append(f'<a href="{esc(local)}">{name}</a>' if local else f'<span class="print-title">{name}</span>')
            if note := known.get("note"):
                item.append(f'<p class="lookup">{esc(note)}</p>')
            extra.append(known.get("group", LOOSE))
        pictures = "".join(
            self.picture(p, record, words.get("title", ""), {q.credit for q in record.photos[n + 1 :]})
            for n, p in enumerate(record.photos)
        )
        if len(record.photos) > 1 and record.key == data.key("https://www.tumblr.com/pittsburghohiovalleyrailroad"):
            count = len(record.photos)
            many = NUMBERS[count - 1] if count <= len(NUMBERS) else str(count)
            pictures = (
                f'<details class="wording"><summary>{many} items from the photo album</summary>{pictures}</details>'
            )
        if not item:
            item, pictures = [pictures], ""
        linked = self.uses(record) + pictures
        connections = f'<div class="connections">{linked}</div>' if linked else ""
        return (
            f'<div class="record" data-subject="{" ".join(self.subjects(record))}" '
            f'data-index="{esc(self.index(record, extra))}"><div class="item">{"".join(item)}</div>{connections}</div>\n'
        )

    def fold(
        self, title: str, body: str, count: int, unit: str, kind: str = "topic", more: str = "", attr: str = ""
    ) -> str:
        tag = "h3" if kind == "place" else "span"
        summary = f'<span class="fold-name">{esc(title)}</span>'
        if more:
            summary += f'<span class="description">{esc(more)}</span>'
        return (
            f'<details class="{kind}"{attr}>\n<summary><{tag} class="fold-label">{summary}</{tag}>'
            f'<span class="amount" data-unit="{unit}">{count} {unit if count != 1 else unit[:-1]}</span></summary>\n'
            f"{body}</details>\n"
        )

    def topic(self, record: data.Record) -> str:
        if record.host() == "youtube.com":
            stills = [p.credit.removesuffix(" (video still)") for p in record.photos]
            return self.words["credits"].get(stills[0], stills[0]) if stills else "Other videos"
        if record.host() == data.BLOG and record.key != data.key("https://www.tumblr.com/pittsburghohiovalleyrailroad"):
            return self.links.get(record.key, {}).get("topic", "Other posts")
        return ""

    def place(self, host: str, records: list[data.Record]) -> str:
        words = self.words["places"].get(host, {})
        if not words:
            self.missing[host] = None
        name = words.get("name") or host
        about = words.get("description", "")
        attr = f' data-host="{esc(host)}"'
        context = (name, about, self.words["groups"].get(words.get("group", ""), ""))
        # the first group's places always fold, so each shows its description
        if len(records) == 1 and words.get("group") != next(iter(self.words["groups"])):
            return f'<div class="place single"{attr}>\n{self.record(records[0], name, context)}</div>\n'
        if not about:
            self.missing[f"{host} description"] = None
            about = self.title(records[0])
        videos = host == "youtube.com"
        topics: dict[str, list[str]] = {}
        for r in records:
            topics.setdefault(self.topic(r), []).append(self.record(r, place=context))
        body = f'<p class="editorial">{esc(self.words["blogNote"])}</p>\n' if host == data.BLOG else ""
        body += "".join(topics.pop("", []))
        unit = "video links" if videos else "posts"
        body += "".join(self.fold(t, "".join(rows), len(rows), unit) for t, rows in topics.items())
        unit = "video links" if videos else "links"
        return self.fold(name, body, len(records), unit, "place", about, attr)

    def offline_order(self, record: data.Record) -> tuple[int, int]:
        """Citations, then pictures, each in the order of their words; unworded ones last."""
        kind, name, table = (
            (0, record.citations[0].text, self.words["citations"])
            if record.citations
            else (1, record.photos[0].id, self.words["photos"])
        )
        return kind, list(table).index(name) if name in table else len(table)

    def render(self) -> tuple[str, str]:
        """(the group menu, the list)."""
        linked = sorted(
            (r for r in self.sources.records if r.urls), key=lambda r: self.order.get(r.key, len(self.order))
        )
        hosts: dict[str, list[data.Record]] = {h: [] for h in self.words["places"]}
        for record in linked:
            hosts.setdefault(record.host(), []).append(record)
        titles = {**self.words["groups"], MORE: "Other websites"}
        groups: dict[str, str] = dict.fromkeys(titles, "")
        for host, records in hosts.items():
            if records:
                group = self.words["places"].get(host, {}).get("group", MORE)
                groups[group if group in groups else MORE] += self.place(host, records)
        offline: dict[str, list[str]] = {}
        for record in sorted((r for r in self.sources.records if not r.urls), key=self.offline_order):
            if record.citations:
                fold = self.words["citations"].get(record.citations[0].text, {}).get("group", LOOSE)
            else:
                fold = PLANS if record.photos[0].kind in ("map", "document") else PICTURES
            offline.setdefault(fold, []).append(self.record(record))
        titles[OTHER] = "Sources without outside links"
        groups[OTHER] = f'<p class="editorial">{esc(self.words["offlineNote"])}</p>\n' + "".join(
            self.fold(name, "".join(rows), len(rows), "sources", "place") for name, rows in offline.items() if rows
        )
        shown = [g for g in groups if groups[g]]
        menu = "".join(f'<li><a href="#{g}">{esc(titles[g])}</a></li>' for g in shown)
        body = "".join(
            f'<section class="source-group site-group" id="{g}" aria-labelledby="{g}-title">\n'
            f'<h2 id="{g}-title">{esc(titles[g])}</h2>\n{groups[g]}</section>\n'
            for g in shown
        )
        return menu, body


def fill(page: str, regions: dict[str, str]) -> str:
    for name, value in regions.items():
        page, found = re.subn(rf"(<!--ps:{name}-->).*?(<!--/ps-->)", lambda m: m[1] + value + m[2], page, flags=re.S)
        if found != 1:
            raise PageError(f"{PAGE_REL} has {found} ps:{name} regions, not 1")
    return page


def unworded(missing: list[str], limit: int = 12) -> str:
    names = [m if len(m) <= 80 else m[:77] + "..." for m in missing[:limit]]
    more = f" and {len(missing) - limit} more" if len(missing) > limit else ""
    return f"History sources: {len(missing)} with no plain wording yet: {'; '.join(names)}{more}"


def write(www: Path) -> None:
    words = load_words()
    renderer = Renderer(data.collect(words["citations"]), words)
    menu, body = renderer.render()
    path = Path(www) / PAGE_REL
    path.write_text(fill(path.read_text(encoding="utf-8"), {"groups": menu, "list": body}), encoding="utf-8")
    if renderer.missing:
        print(unworded(list(renderer.missing)))
