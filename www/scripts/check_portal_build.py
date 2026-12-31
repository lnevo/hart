#!/usr/bin/env hart-python
"""Smoke-test the public portal build: every internal link and asset resolves to a file.

Builds with prepare_site.py into a temp folder (or checks an existing
build with --dist), then checks href/src in every built HTML page and the asset
and link fields of every built data/*.json. External links and #fragments are
skipped; "/x" resolves from the site root. A link to a file the build leaves out on purpose
(prepare_site.py SKIP_FILES, or a folder in SKIP_DIRS) is reported apart, by that name.

--manifest writes a summary of the build (files, HTML pages, share cards, archive
items, industry logos, gallery and fleet items); with --previous it also stops when a count dropped by
more than 10% since that manifest (deploy_hartrailroad.sh passes --force through
as --allow-drop). A --previous path that does not exist also stops, since there
is nothing to compare with (a first deploy); --allow-drop accepts it.

Usage: check_portal_build.py [--dist DIR] [--manifest OUT] [--previous OLD] [--allow-drop]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
hartlib.root.use("www/scripts")
import share_cards  # noqa: E402
import site_timing  # noqa: E402
from photo_tabs import tab_subs  # noqa: E402

# Data fields that pages turn into links or image sources (provenance fields such as
# layout-index "source" name workspace files and are only shown as text).
LINK_KEYS = {
    "src",
    "thumb",
    "logo",
    "img",
    "rotated",
    "href",
    "html",
    "pdf",
    "page",
    "pages",
    "article",
    "more",
    "path",
    "previewSrc",
}
SKIP_SCHEMES = ("http:", "https:", "mailto:", "tel:", "javascript:", "data:")
MAX_DROP = 0.10


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.found.append(value)


def _target(ref: str, base: Path, root: Path) -> Path | None:
    """The file a link points at, or None when it is external, a fragment, or a template."""
    ref = ref.strip()
    if not ref or ref.startswith("#") or ref.startswith("//") or ref.lower().startswith(SKIP_SCHEMES):
        return None
    if "${" in ref or "{{" in ref:
        return None
    path = unquote(urlsplit(ref).path)
    if not path:
        return None
    out = root / path.lstrip("/") if path.startswith("/") else base / path
    return out / "index.html" if path.endswith("/") else out


def _resolves(target: Path, root: Path) -> bool:
    try:
        resolved = target.resolve()
        resolved.relative_to(root.resolve())  # a link climbing out of the site fails
    except ValueError:
        return False
    return resolved.is_file() or (resolved / "index.html").is_file()


def _data_refs(node: object, key: str | None = None) -> Iterator[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            if k != "source":
                yield from _data_refs(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _data_refs(v, key)
    elif isinstance(node, str) and key in LINK_KEYS and ("/" in node or "." in node):
        yield node  # site.json nav "pages" are page ids, not paths


def _page_refs(root: Path) -> Iterator[tuple[Path, str, Path]]:
    """(page, ref, target) for every href/src in the built HTML that points at a site file."""
    for page in sorted(root.rglob("*.html")):
        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8", errors="replace"))
        for ref in parser.found:
            if ref.startswith("/status/"):
                continue  # why: the status portal is built and deployed on its own (factory/status/build.py), not in this tree
            target = _target(ref, page.parent, root)
            if target is not None:
                yield page, ref, target


def _skipped(target: Path, root: Path, files: set[Path], dirs: set[Path]) -> bool:
    try:
        rel = Path(*target.resolve().relative_to(root.resolve()).parts)
    except ValueError:
        return False
    return rel in files or any(d in rel.parents for d in dirs)


def skipped_links(root: Path, files: set[Path], dirs: set[Path]) -> list[str]:
    """Built pages that link a file the build leaves out (SKIP_FILES, or under SKIP_DIRS): always a 404 live."""
    return [
        f"{page.relative_to(root)}: {ref} (skipped by the build)"
        for page, ref, target in _page_refs(root)
        if _skipped(target, root, files, dirs)
    ]


def broken_links(root: Path) -> list[str]:
    bad = []
    for page, ref, target in _page_refs(root):
        if not _resolves(target, root):
            bad.append(f"{page.relative_to(root)}: {ref}")
    for data in sorted((root / "data").glob("*.json")):
        for ref in _data_refs(json.loads(data.read_text(encoding="utf-8"))):
            # Data paths are relative to the site root; a leading "../" is written for the
            # one-folder-deep page that reads the file (briefing/ → ../library/…).
            target = _target(ref.removeprefix("../"), root, root)
            if target is not None and not _resolves(target, root):
                bad.append(f"data/{data.name}: {ref}")
    return bad


class _Ids(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("id", "name") and value:
                self.ids.add(value)


def _drawn_ids(root: Path, page: str) -> set:
    """Anchors a page's script draws from data (js/crew.js gives each spot sheet id=<id> and scrolls to
    the hash on load); verified against the built data, not skipped."""
    if page.rstrip("/") != "crew/industries/index.html":
        return set()
    path = root / "data" / "crew.json"
    sheet = json.loads(path.read_text(encoding="utf-8")).get("spotsheet") or {} if path.is_file() else {}
    return {e["id"] for k in ("industries", "offline", "desk") for e in sheet.get(k) or [] if e.get("id")}


# The Photos tabs whose items js/*.js open from #<tab>/<item id>: the built data file behind each.
PHOTO_TABS = {"rolling-stock": "fleet-gallery.json", "historical": "archive.json", "layout": "gallery.json"}


def tab_slugs(root: Path, tab: str) -> set[str]:
    """Sub-chip hashes a Photos tab reads as chips (#rolling-stock/freight), from the page's own CATS map."""
    return set(tab_subs(root, tab))


def _tab_items(root: Path, tab: str, subs: dict[str, str]) -> list:
    """The items a tab shows: Historical shows only the curated bucket, and Layout only the albums it
    has chips for (the albums the page mounts), so an item outside them has no working link."""
    items = _items(root, PHOTO_TABS[tab])
    if tab == "historical":
        return [i for i in items if i.get("bucket") == "curated"]
    if tab == "layout":
        return [i for i in items if i.get("album") in set(subs.values())]
    return items


def tab_info(root: Path, tab: str) -> tuple[list[str], set[str]]:
    """(ids of the items the tab shows, in order, with "" for a missing id; its chip slugs), read once."""
    subs = tab_subs(root, tab)
    return [str(i.get("id") or "") for i in _tab_items(root, tab, subs)], set(subs)


def tab_id_problems(root: Path, tab: str, info: tuple[list[str], set[str]] | None = None) -> list[str]:
    """Every item a tab opens by id needs a unique id that is not a chip name, or it has no deep link
    and no search record (the chip would open instead)."""
    name = PHOTO_TABS[tab]
    ids, slugs = info or tab_info(root, tab)
    bad = [f"data/{name}: item {n} has no id" for n, i in enumerate(ids) if not i]
    bad += [f"data/{name}: id {i} is used twice" for i in sorted({i for i in ids if i and ids.count(i) > 1})]
    bad += [f"data/{name}: id {i} is a chip name, so its link would open the chip" for i in ids if i in slugs]
    return bad


def _load_index(root: Path) -> tuple[dict | None, list[str]]:
    path = root / "search-index.json"
    if not path.is_file():
        return None, ["search-index.json is missing from the build"]
    try:
        index = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as err:
        return None, [f"search-index.json is not valid JSON: {err}"]
    if (
        not isinstance(index, dict)
        or index.get("version") != 1
        or not isinstance(index.get("records"), list)
        or not index.get("generated")
    ):
        return None, ["search-index.json: expected version 1, generated and a records list"]
    return index, []


class _Anchors:
    """Where a record's #anchor is looked for: a photo tab's data file, or the page's own ids and the ids its
    script draws (each read once)."""

    def __init__(self, root: Path, tab_data: dict[str, tuple[set, set]]) -> None:
        self.root = root
        self.tab_data = tab_data
        self.drawn: dict[str, set] = {}  # ids a page's script draws, read once per page
        self.page_ids: dict[Path, set] = {}  # each anchored page is parsed once

    def photo_problem(self, where: str, anchor: str) -> list[str]:
        # Items are drawn by js/fleet.js, archive.js and gallery.js, so no static id exists: check the id
        # against the data file. A chip name (#rolling-stock/freight) is also a valid sub-hash.
        tab, _, sub = anchor.partition("/")
        ids, slugs = self.tab_data[tab]
        if sub not in slugs and unquote(sub) not in ids:
            return [f"{where}: #{anchor} is not an item id in data/{PHOTO_TABS[tab]}"]
        return []

    def page_problem(self, where: str, page: str, anchor: str, target: Path) -> list[str]:
        file = target.resolve()
        file = file if file.is_file() else file / "index.html"
        if file not in self.page_ids:
            ids = _Ids()
            ids.feed(file.read_text(encoding="utf-8", errors="replace"))
            self.page_ids[file] = ids.ids
        if page not in self.drawn:
            self.drawn[page] = _drawn_ids(self.root, page)
        if unquote(anchor) not in self.page_ids[file] and unquote(anchor) not in self.drawn[page]:
            return [f"{where}: anchor #{anchor} is not in {page}"]
        return []


RECORD_FIELDS = ("title", "url", "kind", "snippet", "text")


def _record_text_problems(where: str, rec: dict, root: Path) -> list[str]:
    bad = []
    if "thumb" in rec:
        thumb = _target(rec["thumb"], root, root)
        if rec["thumb"].startswith("/") or thumb is None or not thumb.is_file() or not _resolves(thumb, root):
            bad.append(
                f"{where} ({rec['url']}): thumb {rec['thumb']!r} must be a built file, site-root-relative with no leading slash"
            )
    if len(rec["snippet"]) > 160 or len(rec["text"]) > 8000:
        bad.append(f"{where} ({rec['url']}): snippet over 160 or text over 8000 characters")
    if "<" in rec["title"] + rec["snippet"] + rec["text"]:
        bad.append(f"{where} ({rec['url']}): markup in a text field")
    return bad


def _record_url_problems(where: str, rec: dict, root: Path, anchors: _Anchors) -> list[str]:
    page, _, anchor = rec["url"].partition("#")
    if rec["url"].startswith("/") or not page:
        return [f"{where}: url {rec['url']!r} must be site-root-relative with no leading slash"]
    target = _target(page, root, root)
    if target is None or not _resolves(target, root):
        return [f"{where}: url {rec['url']} does not resolve to a built file"]
    if page == "photos/index.html" and anchor.partition("/")[0] in PHOTO_TABS and "/" in anchor:
        return anchors.photo_problem(where, anchor)
    if anchor:
        return anchors.page_problem(where, page, anchor, target)
    return []


def _record_problems(n: int, rec: object, root: Path, anchors: _Anchors) -> list[str]:
    where = f"search-index.json record {n}"
    if (
        not isinstance(rec, dict)
        or not set(RECORD_FIELDS) <= set(rec) <= {*RECORD_FIELDS, "thumb", "page"}
        or not all(isinstance(v, str) for v in rec.values())
    ):
        return [f"{where}: needs exactly the string fields {', '.join(RECORD_FIELDS)}, and optionally thumb and page"]
    return _record_text_problems(where, rec, root) + _record_url_problems(where, rec, root, anchors)


def index_problems(root: Path) -> list[str]:
    """search-index.json: the agreed shape, and every record's url (and #anchor) is a built page."""
    index, bad = _load_index(root)
    if index is None:
        return bad
    infos = {tab: tab_info(root, tab) for tab in PHOTO_TABS}
    bad = [p for tab in PHOTO_TABS for p in tab_id_problems(root, tab, infos[tab])]
    anchors = _Anchors(root, {tab: ({i for i in ids if i}, slugs) for tab, (ids, slugs) in infos.items()})
    for n, rec in enumerate(index["records"]):
        bad += _record_problems(n, rec, root, anchors)
    return bad


def _items(root: Path, name: str, key: str = "items") -> list:
    path = root / "data" / name
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get(key) or []


def manifest(root: Path) -> dict[str, int]:
    return {
        "files": sum(1 for p in root.rglob("*") if p.is_file()),
        "html_pages": sum(1 for p in root.rglob("*.html") if p.is_file()),
        "share_cards": sum(1 for p in (root / "assets" / "share").glob("*.jpg")),
        "archive_items": len(_items(root, "archive.json")),
        "industry_logos": sum(1 for i in _items(root, "industries.json", "industries") if i.get("logo")),
        "gallery_items": len(_items(root, "gallery.json")),
        "fleet_items": len(_items(root, "fleet-gallery.json")),
    }


def drops(new: dict[str, int], old: dict[str, int]) -> list[str]:
    return [
        f"{k}: {old[k]} → {new.get(k, 0)}"
        for k in old
        if isinstance(old[k], int) and old[k] and new.get(k, 0) < old[k] * (1 - MAX_DROP)
    ]


THEME_SCRIPT = re.compile(
    r"<script\b(?![^>]*\b(?:defer|async)\b)[^>]*\bsrc=[\"'][^\"']*js/theme\.js(?:\?[^\"']*)?[\"']", re.I
)
# why: agents/ and option/ are temporary hand-made private mockups, owner will remove them
THEME_EXEMPT = {"google542f49f1175c633f.html", "agents/index.html", "option/index.html"}
# why: benchwork/ is a hand-made tool the crew fills by pull request: unlisted but open to anyone with the URL; its pages
# keep their own look. It has no provenance rule on purpose: a page there without noindex stops the build
THEME_EXEMPT_DIRS = ("benchwork/",)


def theme_head_problems(root: Path) -> list[str]:
    out = []
    for page in sorted(root.rglob("*.html")):
        rel = page.relative_to(root).as_posix()
        if rel in THEME_EXEMPT or rel.startswith(THEME_EXEMPT_DIRS):
            continue
        head = re.split(r"</head>|<body\b", page.read_text(encoding="utf-8", errors="replace"), maxsplit=1, flags=re.I)[
            0
        ]
        if not THEME_SCRIPT.search(head):
            out.append(f'{rel}: no <script src="...js/theme.js"> in <head> (load it first, no defer)')
    return out


def _report(found: list[str], header: str, ok: str | None) -> int:
    if found:
        print(f"{len(found)} {header}", file=sys.stderr)
        print("\n".join("  " + b for b in found), file=sys.stderr)
        return 1
    if ok:
        print(ok)
    return 0


def _drop_status(args: argparse.Namespace, summary: dict[str, int]) -> int:
    """3 when the counts fell since the last deploy, or there is no last manifest, and --allow-drop is not given."""
    status = 0
    if args.previous and not Path(args.previous).is_file():
        print(f"No previous deploy manifest at {args.previous}, so count drops cannot be checked.", file=sys.stderr)
        if not args.allow_drop:
            print("Pass --force to deploy anyway (first deploy only).", file=sys.stderr)
            status = 3
    elif args.previous:
        old = json.loads(Path(args.previous).read_text(encoding="utf-8"))
        print("Last deploy: " + ", ".join(f"{k} {v}" for k, v in old.items() if isinstance(v, int)))
        if lost := drops(summary, old):
            print(f"Counts dropped more than {MAX_DROP:.0%} since the last deploy:", file=sys.stderr)
            print("\n".join("  " + d for d in lost), file=sys.stderr)
            if not args.allow_drop:
                print("Pass --force to deploy anyway.", file=sys.stderr)
                status = 3
    return status


def main() -> int:
    with site_timing.part("check-total", always=True) as total:
        return total.status(_main())


def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--dist", help="check this built tree instead of building one")
    parser.add_argument("--manifest", help="write the build summary here (JSON)")
    parser.add_argument("--previous", help="the last deploy's manifest to compare with")
    parser.add_argument("--allow-drop", action="store_true", help="report count drops without failing")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # keep stdout and stderr in order under deploy

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(args.dist) if args.dist else Path(tmp) / "dist"
        if not args.dist:
            subprocess.run([sys.executable, str(SCRIPTS / "prepare_site.py"), str(root)], check=True)
        with site_timing.part("check-links"):
            bad = broken_links(root)
        import prepare_site as build  # only here: it loads the whole build

        skipped = skipped_links(root, build.SKIP_FILES, build.SKIP_DIRS)
        with site_timing.part("check-index"):
            index_bad = index_problems(root)
        theme_bad = theme_head_problems(root)
        summary = manifest(root)

    status = _report(
        bad, "broken internal link(s) in the build:", "Links OK: every internal href/src and data path resolves."
    )
    status |= _report(
        skipped, "link(s) to files the build leaves out (SKIP_FILES / SKIP_DIRS); retarget or remove them:", None
    )
    status |= _report(index_bad, "problem(s) in the search index:", "Search index OK: every record's url resolves.")
    status |= _report(
        theme_bad,
        "page(s) without the theme script in <head>:",
        "Theme script OK: every page loads js/theme.js in <head>.",
    )
    status = share_cards.report() or status  # gaps are a suggestion; a broken card fails
    print("Build: " + ", ".join(f"{k} {v}" for k, v in summary.items()))
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return status or _drop_status(args, summary)


if __name__ == "__main__":
    raise SystemExit(main())
