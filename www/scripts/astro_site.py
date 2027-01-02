#!/usr/bin/env hart-python
"""The pages built with Astro and Tailwind (www/astro): which they are, and building them.

    astro_site.py          # build them and print the folder
A page src/pages/x/y.astro is published as x/y.html, and a route src/pages/x/[id]/y.astro as every x/<id>/y.html it
makes. Like every other file, only git-tracked sources build. The data files the pages are laid out from (DATA) are
inputs too: built ones are not tracked (ADR-036), so they come from a site tree that holds them or their builder.

Node and npm are needed (package.json "engines"). The packages are installed from package-lock.json with npm ci the
first time, and again when the lock file changes; the built pages are kept and reused until an input changes. Both
live under ~/.cache/hart/astro, which every checkout and worktree shares.
"""

from __future__ import annotations

import functools
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from portal_common import PORTAL, PortalBuildError

CACHE = Path.home() / ".cache/hart/astro"
# the files under data/ the pages import as @data/<name>
DATA = (
    "about.json",
    "archive.json",
    "articles.json",
    "bench-sheets.json",  # from SHEET_SOURCES
    "briefing.json",
    "chartiers-lineage.json",
    "crew.json",
    "fleet-gallery.json",
    "gallery.json",
    "industries.json",
    "layout-docs.json",
    "layout-index-cats.json",
    "layout-index.json",
    "lcos-sheets.json",
    "plants-lineage.json",
    "prototype-sources.json",
    "publications.json",
    "site.json",
    "track-plan.json",
    "videos.json",
    "wiring-inventory.json",
)
# the bench sheets, by the name each is published under in build/files/. Each is a whole document: its head is the
# site's (astro/src/pages/build/files/[sheet].astro), and its body, with its own header, footer and scripts, is kept.
SHEET_SOURCES = {
    "main-level-plywood-cut-plan": "www/scripts/sheets/main-level-plywood-cut-plan.html",
    "main-level-lumber-cut-list": "docs/benchwork/main_level/lumber_cut_list.html",
    "main-level-lumber-cut-list-changes": "docs/benchwork/main_level/lumber_cut_list_changes.html",
    "main-level-foam-cut-sheet": "docs/benchwork/main_level/foam_cut_sheet.html",
}
_SHEET = re.compile(
    r"<title>(?P<title>.*?)</title>\s*<meta name=\"description\" content=\"(?P<description>[^\"]*)\">(?P<links>.*?)"
    r"<style>(?P<style>.*?)</style>(?P<body>.*?)(?:</html>\s*)?\Z",
    re.S,
)
# the admin theme's sheets (astro/src/styles/admin/), by the address each is published at. The admin pages link them,
# those still plain HTML too, and so does /status/ (tokens and shell).
ADMIN_SHEETS = {
    "admin/admin-tokens.css": ("tokens",),
    "admin/admin-shell.css": ("shell",),
    "admin/admin-frame.css": ("frame",),
    "admin/admin-mast.css": ("mast",),
    "admin/admin-banner.css": ("banner",),
    "admin/admin-office.css": ("office",),
    "admin/admin-department.css": ("department",),
    "admin/eng/eng.css": ("engineering", "mast", "banner"),
}
KEEP = 4  # builds and installs kept, so checkouts on different branches do not rebuild each other's
_ASSET = re.compile(r'((?:href|src)=")/_astro/')


def _tracked(src: Path) -> list[Path]:
    """The git-tracked files of www/astro, relative to it; none where there is no such folder."""
    if not src.is_dir():
        return []
    out = subprocess.run(["git", "-C", str(src), "ls-files", "-z"], check=True, capture_output=True).stdout.decode()
    return [Path(n) for n in out.split("\0") if n and (src / n).is_file()]


def _route_pattern(route: str) -> str:
    """The pages a route can make: [name] is one folder or file name, [...name] any path."""
    return re.sub(r"\\\[(\\\.\\\.\\\.)?\w+\\\]", lambda m: ".+" if m.group(1) else "[^/]+", re.escape(route))


@functools.cache
def pages(portal: Path = PORTAL) -> dict[str, Path]:
    """{published page ("history/index.html"): its source file} for every Astro page. Which pages a route with a
    [name] makes is known only from a build, so a portal with such a route is built here."""
    sources = [
        rel.relative_to("src/pages").with_suffix(".html").as_posix()
        for rel in _tracked(portal / "astro")
        if rel.is_relative_to("src/pages") and rel.suffix == ".astro"
    ]
    out = {page: portal / "astro/src/pages" / Path(page).with_suffix(".astro") for page in sources if "[" not in page}
    if routes := [page for page in sources if "[" in page]:
        built = build(portal)
        for page in sorted(p.relative_to(built).as_posix() for p in built.rglob("*.html")):
            for route in sorted(
                routes, key=lambda r: "..." in r
            ):  # why: a [...name] route also matches the others' pages
                if page not in out and re.fullmatch(_route_pattern(route), page):
                    out[page] = portal / "astro/src/pages" / Path(route).with_suffix(".astro")
    return out


def _bench_sheets(portal: Path) -> bytes:
    out = []
    for slug, rel in SHEET_SOURCES.items():
        path = portal.parent / rel
        found = _SHEET.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if not found:
            raise PortalBuildError(f"{rel} is not a bench sheet: it needs a title, a description and a style")
        sheet = {"slug": slug, **{k: html.unescape(found[k]) for k in ("title", "description")}}
        sheet["fonts"] = [u for u in re.findall(r'<link rel="stylesheet" href="(https:[^"]+)"', found["links"])]
        out.append(sheet | {"style": found["style"], "body": found["body"].strip()})
    return json.dumps(out, ensure_ascii=False).encode()


def _data(portal: Path, tree: Path | None) -> list[tuple[str, bytes]]:
    """(name, bytes) of each DATA file: the tree's copy, else built now (ADR-036), else the portal's own. One that is committed without what the build fills in (site_package.FILLED)
    is filled here, since the build does that after these pages."""
    out = []
    for name in DATA:
        rel = f"data/{name}"
        if name == "prototype-sources.json":  # worked out from the repo, and published only as the page
            import prototype_sources_page

            try:
                out.append((name, prototype_sources_page.view().encode()))
            except (prototype_sources_page.PageError, OSError, ValueError) as err:
                raise PortalBuildError(f"{rel}, which the Astro pages read, does not build: {err}") from err
            continue
        if name == "bench-sheets.json":  # published only as the pages
            out.append((name, _bench_sheets(portal)))
            continue
        import site_package  # why: it loads the builders, which only a page's data needs

        if tree and rel not in site_package.FILLED and (tree / rel).is_file():
            out.append((name, (tree / rel).read_bytes()))
        elif rel in site_package.FILLED:
            try:
                out.append((name, site_package.build_filled(rel)[""]))
            except site_package.ViewError as err:
                raise PortalBuildError(f"{rel}, which the Astro pages read, does not build: {err}") from err
        elif rel in site_package.VIEWS:
            try:
                out.append((name, site_package.build(rel, site_package.VIEWS[rel]).encode()))
            except site_package.ViewError as err:
                raise PortalBuildError(f"{rel}, which the Astro pages read, does not build: {err}") from err
        elif name == "layout-docs.json":
            import site_views  # why: it loads the builders, which only a page's data needs

            try:
                out.append((name, site_views.build(rel).encode()))
            except site_views.ViewError as err:
                raise PortalBuildError(f"{rel}, which the Astro pages read, does not build: {err}") from err
        elif (portal / rel).is_file():
            out.append((name, (portal / rel).read_bytes()))
    return out


def _node(need: str) -> str:
    """The Node version in use ("24.1.0"); PortalBuildError when Node or npm is missing or too old."""
    if not shutil.which("node") or not shutil.which("npm"):
        raise PortalBuildError(f"Node {need} or later (with npm) is needed to build the site; none is on PATH")
    found = subprocess.run(["node", "--version"], check=True, capture_output=True, text=True).stdout.strip().lstrip("v")
    if [int(n) for n in found.split("-")[0].split(".")] < [int(n) for n in need.split(".")]:
        raise PortalBuildError(f"Node {need} or later is needed to build the site; {shutil.which('node')} is {found}")
    return found


def _digest(parts: list[bytes]) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(len(part).to_bytes(8, "big") + part)
    return h.hexdigest()[:16]


def _run(argv: list[str], cwd: Path, what: str, env: dict[str, str] | None = None) -> None:
    done = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True)
    if done.returncode:
        raise PortalBuildError(f"{what} failed:\n{done.stdout}{done.stderr}".rstrip())


def _prune(pattern: str, keep: Path) -> None:
    old = sorted(CACHE.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    for folder in [p for p in old if p != keep][KEEP - 1 :]:
        shutil.rmtree(folder, ignore_errors=True)


def _install(src: Path, node: str) -> Path:
    """The folder whose node_modules is package-lock.json's, installed with npm ci when there is none."""
    lock = (src / "package-lock.json").read_bytes()
    deps = (
        CACHE / f"deps-{_digest([lock, node.split('.')[0].encode(), f'{sys.platform} {os.uname().machine}'.encode()])}"
    )
    if not (deps / "node_modules").is_dir():
        CACHE.mkdir(parents=True, exist_ok=True)
        print("www/astro: installing packages (npm ci)", flush=True)
        with tempfile.TemporaryDirectory(dir=CACHE, prefix="install-") as tmp:
            for name in ("package.json", "package-lock.json"):
                shutil.copy2(src / name, tmp)
            _run(["npm", "ci", "--no-audit", "--no-fund"], Path(tmp), "npm ci in www/astro")
            deps.mkdir(exist_ok=True)
            try:
                os.rename(Path(tmp) / "node_modules", deps / "node_modules")
            except OSError:
                if not (deps / "node_modules").is_dir():  # another build installing at once is not a failure
                    raise
        _prune("deps-*", deps)
    return deps


def build(portal: Path = PORTAL, tree: Path | None = None) -> Path:
    """The folder holding the built pages and their _astro/ files, building when an input changed. `tree` is a site
    tree whose data files are used where it holds them (the site build's, or the preview's package)."""
    src = portal / "astro"
    files = _tracked(src)
    need = json.loads((src / "package.json").read_text(encoding="utf-8"))["engines"]["node"].removeprefix(">=")
    node = _node(need)
    inputs = [(str(rel), (src / rel).read_bytes()) for rel in files]
    data_files = _data(portal, tree)
    inputs += [(f"data/{name}", text) for name, text in data_files]
    inputs.append(("admin-sheets", json.dumps(ADMIN_SHEETS).encode()))
    key = _digest([node.encode(), *(part for name, data in inputs for part in (name.encode(), data))])
    out = CACHE / f"site-{key}"
    if out.is_dir():
        os.utime(out)
        return out
    deps = _install(src, node)
    os.utime(deps)
    # why: under the install, so Node finds node_modules, and a folder of this run's own, so builds can run at once
    with tempfile.TemporaryDirectory(dir=deps, prefix="build-") as tmp:
        work = Path(tmp)
        for rel in files:
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / rel, work / rel)
        (work / "data").mkdir()
        for name, text in data_files:
            (work / "data" / name).write_bytes(text)
        env = os.environ | {"HART_WWW": str(portal), "HART_DATA": str(work / "data"), "ASTRO_TELEMETRY_DISABLED": "1"}
        _run(["node", str(deps / "node_modules/astro/bin/astro.mjs"), "build"], work, "the Astro build", env)
        for name, parts in ADMIN_SHEETS.items():
            found = [work / "src/styles/admin" / f"{part}.css" for part in parts]
            if all(f.is_file() for f in found):  # why: a test's own www/astro holds none
                (work / "dist" / name).parent.mkdir(parents=True, exist_ok=True)
                text = "".join(f.read_text(encoding="utf-8") for f in found)
                (work / "dist" / name).write_text(text, encoding="utf-8")
        try:
            os.rename(work / "dist", out)
        except OSError:
            if not out.is_dir():
                raise
    _prune("site-*", out)
    return out


def built_page(out: Path, rel: str) -> str:
    """A built page with its style sheets linked from where it is, so it opens under any folder. 404.html is shown at
    any address, so it keeps them at the site root."""
    up = "/" if rel == "404.html" else "../" * rel.count("/")
    return _ASSET.sub(lambda m: f"{m.group(1)}{up}_astro/", (out / rel).read_text(encoding="utf-8"))


def place(dest: Path, portal: Path = PORTAL, skip: frozenset[Path] | set[Path] = frozenset()) -> None:
    """Put the Astro pages and their files into the built tree, but none under a folder of `skip`."""
    sources = [r for r in _tracked(portal / "astro") if r.is_relative_to("src/pages") and r.suffix == ".astro"]
    if not sources:
        return
    out = build(portal, dest)
    built = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    named = {r.relative_to("src/pages").with_suffix(".html").as_posix() for r in sources}
    if missing := sorted({p for p in named if "[" not in p} - set(built)):
        raise PortalBuildError(f"the Astro build made no {', '.join(missing)}")
    for rel in built:
        if skip.intersection(Path(rel).parents):
            continue
        target = dest / rel
        if target.exists():
            raise PortalBuildError(f"{rel} is built from www/astro, but www/ also holds it; remove one of the two")
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".html"):
            target.write_text(built_page(out, rel), encoding="utf-8")
        else:
            shutil.copyfile(out / rel, target)


if __name__ == "__main__":
    print(build())
