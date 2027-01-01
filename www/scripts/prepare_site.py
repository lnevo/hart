#!/usr/bin/env hart-python
"""Build the public operator portal tree that deploy_hartrailroad.sh publishes.

Only git-tracked files are published (never gitignored previews, drafts, or
stray local files), minus the engineering-desk material below. Gallery,
rolling-stock, and historical-archive photos that live in gitignored
../external/ mirrors are vendored in, resized, when present; without the
mirrors (or Pillow) they drop out, unless --require-mirrors is passed: then a
missing mirror or Pillow stops the build (deploy_hartrailroad.sh passes it, so a
deploy from a worktree without media/ cannot strip the photos). The build fails
if the output still names local hosts or paths.

Usage: prepare_site.py [DEST] [--site-url URL] [--require-mirrors] [--full]

The photo stages are reused from the last full run when their inputs are unchanged (see PHOTO_CODE_VERSION);
--full runs them anyway.

This file is the entry point: the CLI, the copy, scrub and check stages, and the order main() runs them in. The
other stages are in portal_photos.py (logos, photos, card thumbs, WebP and the photo cache), portal_head.py (head
tags and provenance), portal_nojs.py (the no-JavaScript header, footer and primer text) and portal_search_index.py
(the search index); portal_common.py holds what they share.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts", "jmri/build/site")
import build_tables_browser  # noqa: E402
import site_package  # noqa: E402
import page_values  # noqa: E402
import site_sources  # noqa: E402
import repo_guide_page  # noqa: E402
import jmri_additions_page  # noqa: E402
import agents_page  # noqa: E402
import system_map_page  # noqa: E402
import prototype_sources_page  # noqa: E402
import page_facts  # noqa: E402
import portal_common  # noqa: E402
import portal_nojs  # noqa: E402
import portal_nojs_pages  # noqa: E402
import portal_sessions  # noqa: E402
import provenance  # noqa: E402  (re-exported, as below)
import site_timing  # noqa: E402
import share_cards  # noqa: E402,F401
import site_views  # noqa: E402
import build_times_last  # noqa: E402
import folder_links  # noqa: E402

# The build's parts live in portal_*.py beside this file. The names below are re-exported, so importers and tests
# keep reading them here; a test that patches one patches it in the module that holds it.
from portal_common import (  # noqa: E402,F401
    LEAK_PATTERNS,
    MIRROR_PREFIXES,
    PORTAL,
    SHARE_DESCRIPTION,
    PortalBuildError,
    _manifest,
    _source,
)
from portal_head import (  # noqa: E402,F401
    _add_head_tags,
    _add_provenance,
    _head_tags,
    _own_description,
    reuse_facts,
    save_facts,
)
from portal_photos import (  # noqa: E402,F401
    ARCHIVE_MAX_PX,
    JPEG_CACHE_ENV,
    JPEG_CACHE_KEEP_DAYS,
    PHOTO_CODE_VERSION,
    PHOTO_STORE,
    PillowMissing,
    _archive_px,
    _card_thumbs,
    _filter_gallery,
    _gallery_thumbs,
    _jpeg_cache,
    _LATE_PAGE_MARKS,
    _jpeg_cache_at,
    _missing_mirrors,
    _photo_code_key,
    _photo_early,
    _photo_late,
    _prune_jpeg_cache,
    _render_jpeg,
    _render_key,
    _vendor_archive_images,
    _vendor_fleet_images,
    _vendor_json_logos,
    _vendor_logo,
    _vendor_logos,
    _vendor_photos,
    _web_jpeg,
    _webp_companions,
)
from portal_search_index import (  # noqa: E402,F401
    INDEX_NAME,
    INDEX_SKIP_PAGES,
    INDEX_TITLE_ONLY,
    SEARCH_THUMB_PX,
    _archive_records,
    _check_index,
    _crew_records,
    _fleet_records,
    _glossary_records,
    _index_record,
    _industry_records,
    _photo_records,
    _search_thumbs,
    build_search_index,
    contains_private_name,
    tab_subs,
)


# Files the site publishes that are built from their sources: BUILT_PAGES are not committed (ADR-036), each site path
# with its builder; FILLED_PAGES are committed without the facts the build fills in. Those made from
# railroad data are built into the site package (jmri/build/site/site_package.py) and taken from it.
BUILT_PAGES = site_views.VIEWS
FILLED_PAGES = list(site_package.FILLED)
# Build scripts, the owner's review desk, and pages that only work at the layout (localhost tools,
# workspace pointers) stay off the public site.
SKIP_DIRS = {Path("scripts"), Path("review"), Path("review-data"), Path("tools"), Path("reference")}
# Engineering-desk pages that name hosts, ports, or deploy steps stay off the public site,
# as do author notes and files no page links to.
SKIP_FILES = {
    Path("README.md"),
    Path("AGENTS.md"),
    Path("data/invites.json"),  # invitation drafts; author reference only
    Path("assets/media/hart-logo.png"),  # favicon source; the built icons are in assets/icons/
    Path("helix/build-status.html"),  # the helix build status is a working file, not published
    Path("helix/files/HART_Neville_Helix_BUILD_STATUS.md"),
}
# Markdown sources for the library articles (the HTML pages are what's published) and invitation drafts.
SKIP_GLOBS = ("docs/*.md",)
# Data must not point into the mirrors (MIRROR_PREFIXES) either; scripts (and inline page scripts) test for that
# prefix when resolving logos and photos, so only data files are checked for it.
DATA_LEAK = re.compile(r"\.\./(?:external|media|ops|docs)/")
LEAK_SUFFIXES = {".html", ".json", ".css", ".md", ".txt", ".svg"}
ZIP_TEXT_SUFFIXES = {".xml", ".py", ".properties", ".txt", ".json"}
ZIP_HOME = re.compile(r"/Users/|/home/[a-z]|[A-Za-z]:\\Users\\")
PRIVATE_ADDRESS = re.compile(r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")
PUBLISHED_ADDRESSES = {"10.99.0.150"}


def _published_files() -> list[Path]:
    """Git-tracked portal files (working-tree content) that belong on the public site."""
    out = subprocess.run(
        ["git", "-C", str(PORTAL), "ls-files", "-z", "--", "."],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    files = []
    for name in filter(None, out.split("\0")):
        rel = Path(name)
        if not (PORTAL / rel).is_file():  # deleted in the working tree
            continue
        if rel in SKIP_FILES or any(d in rel.parents for d in SKIP_DIRS):
            continue
        if any(rel.match(g) for g in SKIP_GLOBS) or rel.suffix == ".pyc" or rel.name == ".DS_Store":
            continue
        files.append(rel)
    return files


def _copy_published(dest: Path, package: Path) -> None:
    for rel in _published_files():
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PORTAL / rel, out)
    # Files the site publishes but does not hold: taken from the site package, with the logos the data may name.
    _, failed = site_sources.copy_sources(package, PORTAL.parent)
    if failed:
        raise PortalBuildError("\n".join(failed))
    for name in _manifest():
        if Path(name) not in SKIP_FILES:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(package / name, dest / name)


_LOCAL_ONLY = re.compile(r"<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*\bdata-local-only\b[^>]*>")


def _strip_local_only(text: str) -> str:
    """Drop every element marked data-local-only (with its contents), not just hide it with JS."""
    while m := _LOCAL_ONLY.search(text):
        tag = m.group(1).lower()
        tags = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
        depth, end = 1, len(text)
        for t in tags.finditer(text, m.end()):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                end = t.end()
                break
        text = text[: m.start()] + text[end:]
    return text


def _strip_local_only_pages(dest_root: Path) -> None:
    for page in dest_root.rglob("*.html"):
        # why: admin/ is signed-in only, so its local links stay
        if page.relative_to(dest_root).parts[0] == "admin":
            continue
        text = page.read_text(encoding="utf-8")
        if "data-local-only" in text:
            page.write_text(_strip_local_only(text), encoding="utf-8")


def _drop_external_paths(node: object) -> None:
    """Remove fields still pointing into ../external/ (source docx/pptx); pages already skip them when public."""
    if isinstance(node, dict):
        for key in [k for k, v in node.items() if isinstance(v, str) and v.startswith(MIRROR_PREFIXES)]:
            del node[key]
        for value in node.values():
            _drop_external_paths(value)
    elif isinstance(node, list):
        for value in node:
            _drop_external_paths(value)


def _strip_external_data(dest_root: Path) -> None:
    for path in sorted((dest_root / "data").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        _drop_external_paths(data)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _zip_leaks(path: Path, rel: Path) -> list[str]:
    hits = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if Path(name).suffix not in ZIP_TEXT_SUFFIXES:
                continue
            for n, line in enumerate(z.read(name).decode("utf-8", errors="replace").splitlines(), 1):
                found = [m.group(0) for m in ZIP_HOME.finditer(line)]
                found += [a for a in PRIVATE_ADDRESS.findall(line) if a not in PUBLISHED_ADDRESSES]
                hits += [f"{rel}!{name}:{n}: {f}" for f in found]
    return hits


def _check_leaks(dest_root: Path) -> list[str]:
    hits = []
    for path in sorted(dest_root.rglob("*.zip")):
        hits += _zip_leaks(path, path.relative_to(dest_root))
    store = page_facts.open_store("leak-facts.json", [__file__, portal_common.__file__])
    for path in sorted(dest_root.rglob("*")):
        if path.suffix not in LEAK_SUFFIXES or not path.is_file():
            continue
        found = store.get(path.read_text(encoding="utf-8", errors="replace"), _leaks_in(path.suffix), path.suffix)
        hits += [f"{path.relative_to(dest_root)}:{n}: {word}" for n, word in found]
    return hits


def _leaks_in(suffix: str):
    # why: what a text of this suffix leaks is a function of the text and the patterns in this file, so it is kept by
    # why: the text's hash and an unchanged file is not scanned again; a hit is kept too, and still fails the build
    def scan(text: str) -> list:
        found = []
        for n, line in enumerate(text.splitlines(), 1):
            if m := LEAK_PATTERNS.search(line) or (suffix == ".json" and DATA_LEAK.search(line)):
                found.append([n, m.group(0)])
        return found

    return scan


def _fill_agents_page(dest_root: Path, package: Path | None = None) -> None:
    # why: the committed page holds no counts, so a count that cannot be read stops the build
    if (dest_root / agents_page.PAGE_REL).is_file():
        try:
            agents_page.write(dest_root, package)
        except agents_page.PageError as exc:
            raise PortalBuildError(str(exc)) from exc


def _fill_system_map(dest_root: Path) -> None:
    # why: the committed page holds no skill or agent lists, so one that cannot be read stops the build
    if (dest_root / system_map_page.PAGE_REL).is_file():
        try:
            system_map_page.write(dest_root)
        except system_map_page.PageError as exc:
            raise PortalBuildError(str(exc)) from exc


def _fill_repo_guide(dest_root: Path, package: Path | None = None) -> None:
    # why: the committed page holds no lists or counts, so a guide that cannot be filled stops the build
    if (dest_root / repo_guide_page.PAGE_REL).is_file():
        try:
            repo_guide_page.write(dest_root, package)
        except (repo_guide_page.PageError, subprocess.CalledProcessError, OSError) as e:
            raise PortalBuildError(f"repository guide not filled: {e}") from e


def _fill_sources_page(dest_root: Path) -> None:
    # why: the committed page holds no list, so one that cannot be read stops the build
    if (dest_root / prototype_sources_page.PAGE_REL).is_file():
        try:
            prototype_sources_page.write(dest_root)
        except (prototype_sources_page.PageError, OSError, ValueError) as e:
            raise PortalBuildError(f"history sources page not filled: {e}") from e


def _refresh_tables_page(dest_root: Path, package: Path | None = None) -> None:
    """Fill the tables file page from tables.xml (its browser data is a built page, _build_pages), and fill the
    repository guide's lists and counts from the checkout, so the published copies always describe
    the current files even when the committed ones are stale."""
    if (dest_root / build_tables_browser.PAGE_REL).is_file():
        try:
            build_tables_browser.write_page(dest_root, package)
        except build_tables_browser.BrowserDataError as exc:  # the page and tables.xml disagree: stop the build
            raise PortalBuildError(str(exc)) from exc
    _fill_agents_page(dest_root, package)
    _fill_system_map(dest_root)
    _fill_repo_guide(dest_root, package)
    _fill_sources_page(dest_root)
    if (dest_root / jmri_additions_page.PAGE_REL).is_file():
        try:
            jmri_additions_page.write(dest_root, package)
        except (jmri_additions_page.PageError, OSError, ValueError) as e:
            print("WARNING: JMRI additions page not refilled, the committed copy is published: %s" % e)


def _build_pages(dest: Path, package: Path | None = None) -> bool:
    # why: a folder of this run's own, so a preview building site-package/ meanwhile cannot half-write what is published
    if package:
        return _pages_from_package(dest, package)
    with tempfile.TemporaryDirectory() as folder:
        return _pages_from_package(dest, Path(folder))


def _pages_from_package(dest: Path, package: Path) -> bool:
    """Stage 1b: build the site package and copy its files into the tree; a view it does not hold is written from its
    builder. False (said on stderr) when a builder fails or returns nothing, when a view is already in the tree (it
    would be committed again, or named in the manifest), or when a written view does not read back as built: a build
    never publishes a stale or missing page in its place."""
    packed = {rel: make for rel, make in BUILT_PAGES.items() if rel in site_package.VIEWS}
    pages = [name for name, (page, _) in page_values.PAGES.items() if (dest / page).is_file() or page in BUILT_PAGES]
    made, failed = site_package.build_folder(package, packed, FILLED_PAGES, sources=False, pages=pages)
    if failed:
        print("\n".join(failed), file=sys.stderr)
        return False
    for rel, make in BUILT_PAGES.items():
        out = dest / rel
        if out.exists():
            print(
                f"{rel} is built by the site build (ADR-036), but the copy stage already put one in the tree: "
                f"untrack it (git rm --cached www/{rel}) or drop it from scripts/published-files.json",
                file=sys.stderr,
            )
            return False
        try:
            if rel in packed:
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(package / rel, out)
            else:
                if rel in site_views.FROM_VALUES:
                    make = functools.partial(site_views.FROM_VALUES[rel], package)
                site_views.write(out, site_views.build(rel, make))  # writes, then reads back
        except site_views.ViewError as e:
            print(e, file=sys.stderr)
            return False
        print(f"Built {rel}")
    for rel in made:
        out = dest / rel
        # why: a committed copy the site publishes gives way to the package's; an equal one keeps its mtime
        if rel not in packed and out.is_file() and out.read_bytes() != (package / rel).read_bytes():
            shutil.copyfile(package / rel, out)
    return True


def _remote_profile_stage(dest: Path, package: Path) -> bool:
    if not site_sources.build_profile(package):
        return False
    (dest / site_sources.PROFILE).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(package / site_sources.PROFILE, dest / site_sources.PROFILE)
    return True


def _unsafe_dest(dest: Path) -> bool:
    """True when rmtree(dest) would delete the repo, the portal, or a folder holding either."""
    repo = Path(
        subprocess.run(
            ["git", "-C", str(PORTAL), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    ).resolve()
    return any(dest == p or dest in p.parents for p in (repo, PORTAL))


def _scrub_site_json(dest: Path) -> None:
    """Stage 3: mark data/site.json public, empty the engineering desk link and drop the localhost tool URLs."""
    site_path = dest / "data" / "site.json"
    site = json.loads(site_path.read_text(encoding="utf-8"))
    site["engDesk"] = ""
    site["public"] = True
    site.pop("tools", None)  # localhost service URLs
    site_path.write_text(json.dumps(site, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _provenance_stage(dest: Path) -> bool:
    """Stage 9: provenance tags, llms.txt, robots.txt, sitemap. False (said on stderr) when a page has no rule."""
    unclassified = _add_provenance(dest)
    if unclassified:
        print("Pages missing from scripts/provenance.json (prototype, fiction, hobby or mixed):", file=sys.stderr)
        print("\n".join("  " + p for p in unclassified), file=sys.stderr)
        return False
    return True


def _leak_stage(dest: Path) -> bool:
    """Stage 12: False (said on stderr) when the finished tree names a local host or path."""
    leaks = _check_leaks(dest)
    if leaks:
        print("Local hosts or paths in the public tree; fix the source or skip the file:", file=sys.stderr)
        print("\n".join("  " + h for h in leaks), file=sys.stderr)
        return False
    return True


def _search_stage(dest: Path) -> None:
    """Stage 13: the search index over the finished tree."""
    index = build_search_index(dest)
    print(f"Search index: {len(index['records'])} records")
    # why: the sitemap's no-JS list is drawn from the index, so it is added after the index and stays out of it
    if portal_nojs_pages.add_sitemap(dest):
        print("No-JS fallbacks: sitemap")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("dest", nargs="?", default=str(PORTAL.parent / ".pages-dist"), help="output folder (replaced)")
    parser.add_argument(
        "--site-url", default=portal_common.SITE_URL, help="public root URL for share tags (default %(default)s)"
    )
    parser.add_argument(
        "--require-mirrors",
        action="store_true",
        help="stop when a public photo's gitignored original (media/, ops/car-cards/) or Pillow is missing",
    )
    parser.add_argument(
        "--full", action="store_true", help="run every photo stage even when the saved run of them still fits"
    )
    parser.add_argument(
        "--against",
        metavar="DIR",
        help="with --pages: DIR holds the base's copy of each named file; a page whose noindex or redirect state "
        "differs from its base copy moves the sitemap and llms.txt, so it is sent to the whole-site build (exit 3)",
    )
    parser.add_argument(
        "--pages",
        nargs="+",
        metavar="FILE",
        help="build only these published files (paths from the repo root or under www/) into dest, with the page "
        "stages and checks of a full build: one-page edits for the golden gate; no photo, view or site-wide stage",
    )
    args = parser.parse_args()
    try:
        return _prepare_pages(args) if args.pages else _prepare(args)
    except PortalBuildError as exc:
        raise SystemExit(str(exc)) from exc


def _page_rels(names: list[str]) -> list[Path] | None:
    # why: the published files, under www/, that --pages names; None (said on stderr) for a name that is not one
    published = set(_published_files())
    rels = []
    for name in names:
        path = Path(name)
        rel = path.relative_to("www") if path.parts[:1] == ("www",) else path
        if rel in published or (rel.as_posix() in _manifest() and rel not in SKIP_FILES):
            rels.append(rel)
        elif rel not in SKIP_FILES and not any(d in rel.parents for d in SKIP_DIRS):
            print(f"--pages: {name} is not a published file", file=sys.stderr)
            return None
    return rels


def _skip_state_moved(names: list[str], against: Path) -> list[str]:
    # why: a named page whose base copy is missing cannot be compared, so it counts as moved
    moved = []
    for name in names:
        if not name.endswith(".html"):
            continue
        path = Path(name)
        base, head = against / name, PORTAL / (path.relative_to("www") if path.parts[:1] == ("www",) else path)
        try:
            before = base.read_text(encoding="utf-8")
            now = head.read_text(encoding="utf-8")
        except OSError:
            moved.append(name)
            continue
        if provenance.skipped(before) != provenance.skipped(now):
            moved.append(name)
    return moved


def _fill_station_maps(dest: Path, rels: list[Path]) -> None:
    for rel in site_package.FILLED:
        if not any(r == Path(rel) or Path(rel) in r.parents for r in rels):
            continue
        try:
            files = site_package.build_filled(rel)
        except site_package.ViewError as e:
            raise PortalBuildError(str(e)) from e
        for name, data in files.items():
            if Path(rel, name) in rels:
                (dest / rel / name).write_bytes(data)


def _prepare_pages(args: argparse.Namespace) -> int:
    # why: build only the named files into args.dest: the copy, then the page stages (no-JS chrome, head tags, provenance,
    # why: the leak check, the search index's own check) on those pages alone; each stage works on one page at a time, so
    # why: the pages come out as in a full build and fail as it fails
    dest = Path(args.dest).resolve()
    if _unsafe_dest(dest):
        print(f"Refusing to replace {dest}: it is the repo, the portal, or a parent of one.", file=sys.stderr)
        return 2
    if (rels := _page_rels(args.pages)) is None:
        return 2
    if args.against and (moved := _skip_state_moved(args.pages, Path(args.against))):
        # why: provenance.skipped() decides whether a page is in the sitemap and llms.txt, which --pages does not write
        print(
            f"--pages: {', '.join(moved)} changed its noindex or redirect state; build the whole site", file=sys.stderr
        )
        return 3
    if dest.exists():
        shutil.rmtree(dest)
    manifest = _manifest()  # why: a manifest-only file has its source outside www/, as _copy_published reads it
    with portal_common.packed() as package:
        site_sources.copy_sources(package, PORTAL.parent, only=[r.as_posix() for r in rels if r.as_posix() in manifest])
        for rel in [
            *rels,
            Path("data/site.json"),
        ]:  # why: the no-JS header and footer are drawn from the scrubbed site.json
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2((package if rel.as_posix() in manifest else PORTAL) / rel, out)
        if agents_page.PAGE_REL in rels:
            page_values.write(package, ["agents"])
            _fill_agents_page(dest, package)
        _fill_station_maps(dest, rels)
        _fill_system_map(dest)
        _fill_repo_guide(dest)
        _fill_sources_page(dest)
    _scrub_site_json(dest)
    _strip_external_data(dest)
    if grid := [
        r.as_posix()
        for r in rels
        if r.suffix == ".html"
        and any(m in (dest / r).read_text(encoding="utf-8", errors="replace") for m in _LATE_PAGE_MARKS)
    ]:
        # why: card thumbnails and WebP companions write picture files outside the page, and only a full build says
        # why: what they change; the marks are the late photo stage's own tests for a page it rewrites
        print(f"--pages: {', '.join(grid)} shows a picture, video or card grid; build the whole site", file=sys.stderr)
        return 3
    _strip_local_only_pages(dest)
    portal_nojs.nojs_stage(dest)
    _add_head_tags(dest)
    if not _provenance_stage(dest) or not _leak_stage(dest):
        return 1
    build_search_index(dest)
    folder_links.stage(dest)
    print(f"Prepared {len(rels)} page(s) → {dest}", flush=True)
    return 0


def _prepare(args: argparse.Namespace) -> int:
    """Build the public tree into args.dest; the exit code main() returns. PortalBuildError stops a stage."""
    if args.require_mirrors and (missing := _missing_mirrors()):
        print(
            f"Refusing to build: {len(missing)} public photo original(s) are missing, so they would vanish from the site.\n"
            "media/ and ops/car-cards/ are gitignored and exist only in the main checkout; in a worktree, symlink them\n"
            "from there (ln -s <main>/media media; ln -s <main>/ops/car-cards ops/car-cards) or deploy from the main checkout.",
            file=sys.stderr,
        )
        print(
            "\n".join("  " + m for m in missing[:10])
            + (f"\n  … and {len(missing) - 10} more" if len(missing) > 10 else ""),
            file=sys.stderr,
        )
        return 4
    portal_common.SITE_URL = args.site_url.rstrip("/") + "/"
    reuse_facts(not args.full)
    dest = Path(args.dest).resolve()
    if _unsafe_dest(dest):
        print(f"Refusing to replace {dest}: it is the repo, the portal, or a parent of one.", file=sys.stderr)
        return 2
    if dest.exists():
        shutil.rmtree(dest)
    with site_timing.part("build-total", always=True) as total, portal_common.packed() as package:
        return total.status(_prepare_stages(args, dest, package))


def _prepare_stages(args: argparse.Namespace, dest: Path, package: Path) -> int:
    """The stages of _prepare, each a row in the step-timings log (site_timing: the four big ones always)."""
    part = site_timing.part
    with part("copy"):
        _copy_published(dest, package)
        print(build_times_last.place(dest, PORTAL))  # why: the feed is gitignored (wiki/projects/timings.md)
    with part("build-pages", always=True) as stage:
        if not stage.ok(_build_pages(dest, package)):
            return 1
    with part("remote-profile") as stage:
        if not stage.ok(_remote_profile_stage(dest, package)):
            return 1
    with part("sessions"):
        portal_sessions.sessions_stage(dest, PORTAL.parent, strict=args.require_mirrors)
    with part("tables-page"):
        _refresh_tables_page(dest, package)
    _scrub_site_json(dest)
    with part("photo-early", always=True):
        early_stamp, early_files, reused = _photo_early(dest, args.full)
    _strip_external_data(dest)

    # 404.html is a tracked page (site-root links); the web server must point error_page 404 at it
    # (nginx; .htaccess is ignored).
    _strip_local_only_pages(dest)
    with part("nojs"):
        portal_nojs.nojs_stage(dest)  # static header, footer and primer text for visitors without JavaScript
    with part("head-tags"):
        _add_head_tags(dest)
    with part("provenance") as stage:
        if not stage.ok(_provenance_stage(dest)):
            return 1
    with part("photo-late", always=True):
        _photo_late(dest, early_stamp, early_files, args.full)
    with part("leak-check") as stage:
        if not stage.ok(_leak_stage(dest)):
            return 1
    with part("search", always=True):
        _search_stage(dest)
    with part("folder-links"):
        folder_links.stage(dest)  # why: last, as the stages above match pages by index.html
    save_facts()
    if not reused:  # a reused run touches no cache entry, so pruning by last use would empty the cache
        with part("cache-prune"):
            _prune_jpeg_cache()
    print(f"Prepared public portal tree → {dest}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
