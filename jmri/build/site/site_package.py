#!/usr/bin/env hart-python
"""The website's files that are made from railroad data, gathered into one folder, site-package/ (gitignored).

    python3 jmri/build/site/site_package.py             # (make site-package) build the folder
    python3 jmri/build/site/site_package.py --list      # the views' paths in it (--list-tracked: those also committed)
    python3 jmri/build/site/site_package.py --tracked   # write the committed copies into www/ (--only PATH)

Each file sits at its path in the site. contents.json lists them and names the HART commit they were made from.
The site build and the local preview take these files from the folder. It also holds what site_sources.py names:
the listed documents, the operator logos and the remote dispatcher's profile. page-values/ holds the numbers and
lists pages state about the checkout (page_values.py), which are not published.

VIEWS are not committed (ADR-036); TRACKED are committed too; FILLED are committed without the facts the build fills in
(hartops.map_revision). Each maps a path to the builder that returns its checked text or raises one of ERRORS. The two layout indexes are built once per process: the CATS index joins to
the layout index.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import functools
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib", "jmri/build/site", "docs/wiring/scripts")
import build_cats_layout_index  # noqa: E402
import build_layout_index  # noqa: E402
import build_wiring_json  # noqa: E402
import lcos_head_rules as lcos_sheets  # noqa: E402
import page_values  # noqa: E402
import png_stamp  # noqa: E402
import site_sources  # noqa: E402
import tables_data  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PORTAL = ROOT / "www"
FOLDER = ROOT / "site-package"
CONTENTS = "contents.json"


def _load_tool(rel: str):
    """A repo tool whose folder is not put on the path, loaded by path."""
    spec = importlib.util.spec_from_file_location(Path(rel).stem, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_industries_json = _load_tool("ops/hart-ops/publications/build_industries_json.py")


class ViewError(Exception):
    """A view that cannot be built or written; the message names it and says why."""


class SourceAbsent(OSError):
    """The source is a file only the owner's Mac holds."""


@functools.cache
def _layout_index() -> dict:
    return build_layout_index.build()


def _layout_index_text() -> str:
    return build_layout_index.index_text(_layout_index())


def _cats_index_text() -> str:
    return build_cats_layout_index.index_text(le_index=_layout_index())


def _crew_json() -> str:
    try:
        return _load_tool("ops/hart-ops/publications/build_crew_json.py").build()
    except (
        SystemExit
    ) as err:  # why: build() exits on a crew master that fails its schema; a caller gets it as a problem
        raise ViewError(str(err)) from err


# site path -> builder of its checked text
VIEWS = {
    "data/crew.json": _crew_json,
    tables_data.OUT_REL.as_posix(): tables_data.view,
    build_layout_index.OUT_JSON.relative_to(PORTAL).as_posix(): _layout_index_text,
    build_cats_layout_index.OUT_JSON.relative_to(PORTAL).as_posix(): _cats_index_text,
    build_wiring_json.OUT_REL: build_wiring_json.view,
    build_industries_json.OUT_REL: build_industries_json.view,
    lcos_sheets.OUT_REL: lcos_sheets.view,
}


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
        raise SourceAbsent(f"no grid workbook at {grid.GRID} (it lives in the local media mirror)")
    return grid.svg(grid.GRID)


TRACKED: dict[str, Callable[[], str | bytes | dict[str, bytes]]] = {
    "build/track-plan.html": _levels_page,
    "assets/behind/lcos-node-grid.svg": _node_grid,
}

FILLED: dict[str, Callable[[], str | bytes | dict[str, bytes]]] = {
    "data/publications.json": lambda: _map_files()["data/publications.json"],
    "crew/maps": _map_pages,
}

# what a builder raises when its sources are broken or what it built fails a check
ERRORS = (
    tables_data.BrowserDataError,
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


def build_tracked(rel: str) -> dict[str, bytes]:
    try:
        got = {**TRACKED, **FILLED}[rel]()
    except (*ERRORS, ViewError, ValueError) as err:
        raise ViewError(f"Cannot build {rel}:\n{err}") from err
    if isinstance(got, dict):
        return got
    return {"": got.encode("utf-8") if isinstance(got, str) else got}


def _write_files(root: Path, rel: str, files: dict[str, bytes]) -> list[str]:
    made = []
    for name, data in files.items():
        path = f"{rel}/{name}" if name else rel
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
        made.append(path)
    return made


def write_tracked(root: Path = PORTAL, only: list[str] | None = None) -> list[str]:
    failed = []
    for rel in TRACKED if only is None else only:
        try:
            files = build_tracked(rel)
        except ViewError as err:
            failed.append(str(err))
            continue
        _write_files(root, rel, files)
    return failed


def _held(folder: Path) -> list[str]:
    try:
        return json.loads((folder / CONTENTS).read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        return []


def _commit() -> str:
    done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return done.stdout.strip()


def build_folder(
    folder: Path = FOLDER,
    views: dict | None = None,
    tracked: list[str] | None = None,
    sources: bool = True,
    pages: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Build the package into `folder`: (the paths written, the error of each that was not). A file an earlier build
    held and this one did not write is removed, so nothing takes it stale. A TRACKED file whose source this machine
    lacks is its committed copy."""
    folder.mkdir(parents=True, exist_ok=True)
    before = _held(folder)
    made, failed = [], []
    for rel, make in (VIEWS if views is None else views).items():
        try:
            write(folder / rel, build(rel, make))
            made.append(rel)
        except ViewError as err:
            failed.append(str(err))
    for rel in [*TRACKED, *FILLED] if tracked is None else tracked:
        try:
            files = build_tracked(rel)
        except ViewError as err:
            if not isinstance(err.__cause__, SourceAbsent):
                failed.append(str(err))
                continue
            print(f"{rel}: {err.__cause__}; the committed copy is taken")
            files = {"": (PORTAL / rel).read_bytes()}
        made += _write_files(folder, rel, files)
    made += page_values.write(folder, pages)
    if sources:
        copied, missing = site_sources.copy_sources(folder, ROOT)
        made, failed = made + copied, failed + missing
        if site_sources.build_profile(folder):
            made.append(site_sources.PROFILE)
        else:
            failed.append(f"Cannot build {site_sources.PROFILE}")
    for rel in set(before) - set(made):
        (folder / rel).unlink(missing_ok=True)
    contents = {"commit": _commit(), "files": sorted(made)}
    (folder / CONTENTS).write_text(json.dumps(contents, indent=2) + "\n", encoding="utf-8")
    return made, failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the views' paths and build nothing")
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
        print("\n".join(VIEWS))
        return 0
    made, failed = build_folder()
    print(f"wrote {len(made)} files to {FOLDER.name}/")
    if failed:
        print("\n".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
