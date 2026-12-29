#!/usr/bin/env hart-python
"""The files the website publishes that are built from their sources, not committed (ADR-036).

    python3 www/scripts/site_views.py           # (make site-data) build every view into www/, for the local preview
    python3 www/scripts/site_views.py --list    # the views' paths under www/, one a line

VIEWS maps each view's path in the site to the builder that returns its checked text or raises one of ERRORS. The
site build (prepare_site.py, stage 1b) writes each into the build it uploads and stops when one cannot be
built; the local preview (serve_portal.py) builds them all into www/ when it starts, and removes the local copy of
one that cannot be built, so a page there never reads a missing or stale file without saying so. The files are
gitignored; factory/check.sh builds each in memory and runs its checks (its own step in factory/pipeline/checks.toml).

The two layout indexes are built once per process: the CATS index joins to the layout index.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import functools
import importlib.util
import json
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib", "factory/audit")

HERE = Path(__file__).resolve().parent
hartlib.root.use("www/scripts")
import build_cats_layout_index  # noqa: E402
import build_industries_json  # noqa: E402
import build_layout_index  # noqa: E402
import build_tables_browser  # noqa: E402
import build_wiring_json  # noqa: E402  (puts docs/wiring/scripts on the path)
import lcos_head_rules as lcos_sheets  # noqa: E402  docs/wiring/scripts/lcos_head_rules.py
import png_stamp  # noqa: E402

PORTAL = HERE.parent
BUILD = "make site-data"


def _load_tool(rel: str):
    """A repo tool outside www/scripts, loaded by path once (tools/ops is not a package)."""
    spec = importlib.util.spec_from_file_location(Path(rel).stem, PORTAL.parent / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ViewError(Exception):
    """A view that cannot be built or written; the message names it and says why."""


@functools.cache
def _layout_index() -> dict:
    return build_layout_index.build()


def _layout_index_text() -> str:
    return build_layout_index.index_text(_layout_index())


def _cats_index_text() -> str:
    return build_cats_layout_index.index_text(le_index=_layout_index())


# why: the rule page's data carries rule text, so it sits under admin/, which the site serves only after sign-in
def _rulings_text() -> str:
    import check_rulings

    root = PORTAL.parent
    registry, archive = check_rulings.REGISTRY, check_rulings.ARCHIVE
    try:
        rows = check_rulings.parse(check_rulings.current(root, registry), registry, "ruling")[0]
        gone = check_rulings.parse(check_rulings.current(root, archive), archive, "withdrawn")[0]
    except check_rulings.RulingsError as err:
        raise ViewError(str(err)) from err
    return json.dumps({"ruling": rows, "withdrawn": gone}, ensure_ascii=False) + "\n"


# site path -> builder of its checked text
VIEWS = {
    "admin/data/rulings.json": _rulings_text,
    build_tables_browser.OUT_REL.as_posix(): build_tables_browser.view,
    build_layout_index.OUT_JSON.relative_to(PORTAL).as_posix(): _layout_index_text,
    build_cats_layout_index.OUT_JSON.relative_to(PORTAL).as_posix(): _cats_index_text,
    build_wiring_json.OUT_REL: build_wiring_json.view,
    build_industries_json.OUT_REL: build_industries_json.view,
    lcos_sheets.OUT_REL: lcos_sheets.view,
}


def _crew_json() -> str:
    try:
        return _load_tool("ops/hart-ops/publications/build_crew_json.py").build()
    except (
        SystemExit
    ) as err:  # why: build() exits on a crew master that fails its schema; a caller gets it as a problem
        raise ViewError(str(err)) from err


@functools.cache
def _map_files() -> dict[str, bytes]:
    from hartops import map_revision

    return map_revision.site_files()


def _map_pages() -> dict[str, bytes]:
    return {rel.removeprefix("crew/maps/"): data for rel, data in _map_files().items() if rel.startswith("crew/maps/")}


# why: Layout and Documents entries (P-5B2); a producer loads on first use, so the build needs no openpyxl
def _levels_page() -> str:
    page = _load_tool("jmri/build/anyrail/levels_page.py")
    try:
        return page.render(page.HERE / "levels")[0]
    except page.LevelsPageError as err:
        raise ViewError(str(err)) from err


def _node_grid() -> str:
    try:
        grid = _load_tool("docs/wiring/scripts/node_grid_svg.py")
    except ImportError as err:
        raise ViewError(f"Cannot build the node grid: {err}") from err
    if not grid.GRID.is_file():
        raise OSError(f"no grid workbook at {grid.GRID} (it lives in the local media mirror)")
    return grid.svg(grid.GRID)


TRACKED: dict[str, Callable[[], str | bytes | dict[str, bytes]]] = {
    "data/crew.json": _crew_json,
    "data/publications.json": lambda: _map_files()["data/publications.json"],
    "crew/maps": _map_pages,
    "build/track-plan.html": _levels_page,
    "assets/behind/lcos-node-grid.svg": _node_grid,
}

# what a builder raises when its sources are broken or what it built fails a check
ERRORS = (
    build_tables_browser.BrowserDataError,
    build_layout_index.LayoutIndexError,
    build_cats_layout_index.CatsIndexError,
    build_wiring_json.WiringDataError,
    build_industries_json.IndustriesError,
    lcos_sheets.LcosRulesError,
    png_stamp.PngError,
    OSError,
)


def build(rel: str, make=None) -> str:
    """The text of view `rel`, from `make` (VIEWS[rel] when None). ViewError when the builder fails or returns
    nothing."""
    make = VIEWS[rel] if make is None else make
    try:
        text = make()
    except ERRORS as err:
        raise ViewError(f"Cannot build {rel}:\n{err}") from err
    if not isinstance(text, str) or not text.strip():
        raise ViewError(f"Cannot build {rel}:\nits builder returned no page")
    return text


def write(out: Path, text: str) -> None:
    """Write a view and read it back; ViewError when either fails."""
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        back = out.read_text(encoding="utf-8")
    except OSError as err:
        raise ViewError(f"cannot write {out}: {err.strerror or err}") from err
    if back != text:
        raise ViewError(f"{out} reads back different from the text written")


def refresh(root: Path = PORTAL, views: dict | None = None) -> list[str]:
    """Build every view into `root` (www/ by default). A view that cannot be built has its old copy removed, so
    nothing serves it stale; returns the error of each such view (empty when all were written)."""
    root = Path(root)
    if not root.is_dir():
        raise ViewError(f"{root} is not a folder")
    failed = []
    for rel, make in (VIEWS if views is None else views).items():
        out = root / rel
        try:
            write(out, build(rel, make))
        except ViewError as err:
            try:
                out.unlink(missing_ok=True)
            except OSError as gone:
                err = f"{err}\n(and cannot remove the old {out}: {gone.strerror or gone})"
            failed.append(str(err))
    return failed


def build_tracked(rel: str) -> dict[str, bytes]:
    try:
        got = TRACKED[rel]()
    except (*ERRORS, ViewError) as err:
        raise ViewError(f"Cannot build {rel}:\n{err}") from err
    if isinstance(got, dict):
        return got
    return {"": got.encode("utf-8") if isinstance(got, str) else got}


def write_tracked(root: Path = PORTAL, only: list[str] | None = None) -> list[str]:
    failed = []
    for rel in TRACKED if only is None else only:
        try:
            files = build_tracked(rel)
        except ViewError as err:
            failed.append(str(err))
            continue
        for name, data in files.items():
            out = root / rel / name if name else root / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    return failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the views' paths under www/ and build nothing")
    ap.add_argument("--list-tracked", action="store_true", help="print the tracked paths under www/ it can write")
    ap.add_argument("--tracked", action="store_true", help="write the tracked files and folders into www/")
    ap.add_argument(
        "--only", action="append", metavar="PATH", help="with --tracked, only this path under www/ (repeatable)"
    )
    args = ap.parse_args(argv)
    if args.list_tracked:
        print("\n".join(f"www/{rel}" for rel in TRACKED))
        return 0
    if args.only and not args.tracked:
        ap.error("--only goes with --tracked")
    if args.tracked:
        unknown = [rel for rel in args.only or [] if rel not in TRACKED]
        if unknown:
            ap.error(f"not a tracked path: {', '.join(unknown)} (see --list-tracked)")
        failed = write_tracked(only=args.only)
        print("\n".join(failed), file=sys.stderr)
        return 1 if failed else 0
    if args.list:
        print("\n".join(f"www/{rel}" for rel in VIEWS))
        return 0
    failed = refresh()
    for rel in VIEWS:
        if (PORTAL / rel).is_file():
            print(f"wrote www/{rel}")
    if failed:
        print("\n".join(failed), file=sys.stderr)
        print(f"{len(failed)} of {len(VIEWS)} views not built; their local copies are removed", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
