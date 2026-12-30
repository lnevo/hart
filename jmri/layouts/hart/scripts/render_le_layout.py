#!/usr/bin/env hart-python
"""Render the true JMRI Layout Editor geometry (turnouts + track segments)
from a JMRI panel XML to PNG(s).

Uses real LE coordinates (positionablepoint x/y and layoutturnout
xa/ya..xd/yd leg endpoints), so paths are fully contiguous and every turnout
is shown exactly as wired. Supports a whole-layout render and a set of
professional, zoomed control-point views. Its parts: render_le_geometry.py reads the panel, render_le_draw.py
draws a view; SOURCES lists the three files, which build_layout_index.py hashes into the site PNG's stamp.

Usage:
    # whole layout
    python3 jmri/layouts/hart/scripts/render_le_layout.py <panel.xml> <out.png>
    # full professional view set into a directory
    python3 jmri/layouts/hart/scripts/render_le_layout.py <panel.xml> --all-views <out_dir>
    # single custom window
    python3 jmri/layouts/hart/scripts/render_le_layout.py <panel.xml> <out.png> \
        --title "West Yard" --xwin 440 630
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
try:  # why: a copy outside the repo (a test temp file) relies on hartlib already being importable
    import hartlib.root
except ImportError:  # why: run as a script, find the repo hartlib above this file
    sys.path[:0] = [
        str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
    ][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
    import hartlib.root  # noqa: E402

# its parts sit beside it; build_layout_index.py loads this file by path
hartlib.root.use("jmri/layouts/hart/scripts")
# mast icon sizes, as build_layout_le.py places them; the schematic's signals file
from hartlib.layout import bands  # noqa: E402
from hartlib.layout import layer_files  # noqa: E402
from hartlib.core.errors import HartlibError  # noqa: E402
from hartlib.layout import level_masts  # noqa: E402

# the parts, re-exported: callers and tests read them here
import render_le_draw  # noqa: E402
from render_le_draw import (  # noqa: E402,F401
    DIVERGE,
    KIND_COLOUR,
    MAIN,
    OVERVIEW_W,
    PAD,
    POINT,
    SIDE,
    SIGNAL,
    TOP,
    UNLISTED,
    WINDOW_W,
    Frame,
    LegendEntry,
    ViewOpts,
    Visible,
)
from render_le_geometry import (  # noqa: E402,F401
    Decor,
    Geometry,
    Label,
    MastIcon,
    Point,
    RenderError,
    Segment,
    Shape,
    StationIcon,
    TurnoutRow,
    arc_points,
    bezier_points,
    find_panel,
    icon_box,
    load_decor,
    load_geometry,
    shape_outline,
)

# this file and its parts: what the drawing depends on, for a stamp of its inputs
SOURCES = (Path(__file__).resolve(), HERE / "render_le_geometry.py", HERE / "render_le_draw.py")

KINDS_FILE = layer_files.path("signals")  # the schematic's signals file; --kinds-sheet picks its section
KINDS_SHEET = "lower"

OS = "OS Switch "
TRACK = "Track "


class View(NamedTuple):
    """One --all-views picture: its title, and the OS blocks and tracks it shows, by their JMRI block names. Its subtitle
    lists them and its x window is where the panel has them; a view that names none draws the whole railroad."""

    title: str
    switches: tuple[str, ...] = ()
    tracks: tuple[str, ...] = ()


# Professional panel views, by the end of their file name.
VIEWS = {
    "01_overview": View("HART CTC — Full Railroad"),
    "02_brick_plane": View("Brick & Plane", ("OS Switch 1", "OS Switch 3", "OS Switch 5")),
    "03_barn_engine_house": View(
        "Barn & Engine House",
        ("OS Switch 7", "OS Switch 7b", "OS Switch 9", "OS Switch 11", "OS Switch 13"),
        ("Track Scale", "Track Barn", "Track EH-1", "Track EH-2", "Track EH-3"),
    ),
    "04_south_yard": View(
        "South Yard Ladder",
        ("OS Switch 15", "OS Switch 17", "OS Switch 19", "OS Switch 21"),
        ("Track S-R", "Track S-1", "Track S-2", "Track S-3", "Track S-4"),
    ),
    "05_east_end": View(
        "East End Ladder",
        (
            "OS Switch 23a",
            "OS Switch 23b",
            "OS Switch 25",
            "OS Switch 27",
            "OS Switch 29",
            "OS Switch 31",
            "OS Switch 33",
        ),
        ("Track East Lead",),
    ),
    "06_princess": View(
        "Princess",
        ("OS Switch 35a", "OS Switch 35b", "OS Switch 37", "OS Switch 39"),
        ("Track K-1", "Track K-2"),
    ),
}


def view_subtitle(view: View, geometry: Geometry) -> str:
    """What the view shows: "OS Switch 1 / 3 / 5 + Track ...", or for the whole railroad its number of switches."""
    if not view.switches:
        return f"all {len(geometry[2])} switches"
    return " + ".join(
        prefix + " / ".join(name.removeprefix(prefix) for name in names)
        for prefix, names in ((OS, view.switches), (TRACK, view.tracks))
        if names
    )


def view_window(view: View, geometry: Geometry) -> tuple[float, float] | tuple[None, None]:
    """The x range of the turnouts and tracks the view names ((None, None) for the whole railroad); the drawing adds its
    margin (PAD). RenderError on a name the panel lacks."""
    if not view.switches:
        return None, None
    _pp, legs, turnouts, segs, _signals, _stations = geometry
    at: defaultdict[str, list[float]] = defaultdict(list)
    for t in turnouts:
        for block in t["blocks"]:
            at[block] += [t["cen"][0], *(p[0] for (ident, _leg), p in legs.items() if ident == t["ident"])]
    for s in segs:
        at[s.block] += [s.a[0], s.b[0]]
    missing = [name for name in view.switches + view.tracks if name not in at]
    if missing:
        raise RenderError(f"view {view.title}: the panel has no {', '.join(missing)}")
    xs = [x for name in view.switches + view.tracks for x in at[name]]
    return min(xs), max(xs)


# The legend's first row of swatches, drawn under every view.
LEGEND_ROW = (
    LegendEntry(0, MAIN, 6, "mainline"),
    LegendEntry(120, SIDE, 3, "yard/siding"),
    LegendEntry(250, DIVERGE, 5, "diverging leg"),
    LegendEntry(400, POINT, 0, "control point (turnout)"),
    LegendEntry(590, SIGNAL, 0, "signal facing"),
)

render_view = render_le_draw.render_view


def view_opts(
    xmin: float | None = None, xmax: float | None = None, decor: Decor | None = None, fixed_scale: float | None = None
) -> ViewOpts:
    return ViewOpts(LEGEND_ROW, xmin, xmax, decor, fixed_scale)


class MastKindsError(HartlibError, ValueError):
    """A --kinds signals file mast_kinds cannot use; the message names the file and what is wrong."""


def positive(text: str) -> float:
    """A --scale above zero."""
    try:
        v = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from exc
    if not v > 0 or math.isinf(v):
        raise argparse.ArgumentTypeError(f"{text!r}: the scale must be above zero")
    return v


def mast_kinds(path: str | Path, sheet: str | None = None) -> dict[str, str]:
    """{mast user name: kind} from a schematic signals file's `signals` list (mast, kind): hart's signals.json, a
    section per sheet (hartlib.layout.layer_files), read at `sheet`'s section (lower when None), or a plain signals file (the plugin's
    signals command's output). Names take the layer-1 `mast_prefix` of `sheet`'s section of the plan_overrides.json beside a
    sectioned file, or of the NAME.plan_overrides.json beside a plain NAME.signals.json, or "Mast " when it sets none; a bumper mast's name is whole (level_masts.with_prefix).
    MastKindsError on a file it cannot use, a sheet it has no section for, a `sheet` given for a plain file, or a mast listed twice."""
    path = Path(path)
    prefix = "Mast "
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        sectioned = isinstance(data, dict) and data.get(layer_files.SECTIONS) is True
        if sectioned:
            sheet = sheet or KINDS_SHEET
            data = layer_files.section_of(layer_files.parse(text, "signals", str(path)), sheet, str(path))
        rows = data["signals"]
        if not isinstance(rows, list):
            raise TypeError("signals is not a list")
    except (OSError, ValueError, KeyError, TypeError) as e:  # a LayerFileError is a ValueError
        raise MastKindsError(f"--kinds {path}: cannot read a signals list ({e})") from e
    if not sectioned and sheet is not None:
        raise MastKindsError(
            f"--kinds-sheet {sheet}: {path.name} has no sections; the sheet applies only to a sectioned signals.json"
        )
    over = (
        layer_files.path("plan_overrides", path.parent)
        if sectioned
        else path.with_name(path.name.replace(".signals.json", ".plan_overrides.json"))
    )
    if over.exists() and over != path:
        try:
            layer = (
                layer_files.read("plan_overrides", sheet or KINDS_SHEET, path.parent)
                if sectioned
                else json.loads(over.read_text(encoding="utf-8"))
            )
            prefix = layer.get("mast_prefix", prefix)
            if not isinstance(prefix, str):
                raise TypeError(f"mast_prefix {prefix!r} is not text")
        except (OSError, ValueError, AttributeError, TypeError) as e:
            raise MastKindsError(f"--kinds: cannot read {over} for the mast prefix ({e})") from e
    out: dict[str, str] = {}
    for r in rows:
        if not isinstance(r, dict) or not r.get("mast") or r.get("kind") not in KIND_COLOUR:
            raise MastKindsError(
                f"--kinds {path}: each signal needs a mast and a kind of {', '.join(KIND_COLOUR)}: {r!r}"
            )
        name = level_masts.with_prefix(r["mast"], prefix)
        if name in out:
            raise MastKindsError(f"--kinds {path}: {name} is listed twice")
        out[name] = r["kind"]
    return out


DEFAULT_TITLE = "HART Layout"


def main(argv: list[str] | None = None) -> int:
    """The command: 0 when drawn, 1 with the message when the panel or the signals file cannot be used."""
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path, nargs="?")
    ap.add_argument(
        "--all-views",
        type=Path,
        metavar="OUTDIR",
        help="draw every VIEWS view into OUTDIR, each with its own title and window, all but the overview from the lowest "
        "level's panel unless --panel names one; --labels, --scale, "
        "--curves and --kinds apply to each",
    )
    ap.add_argument("--title", help=f"the one view's title (default: {DEFAULT_TITLE})")
    ap.add_argument("--subtitle", help="the one view's subtitle (default: none)")
    ap.add_argument("--xwin", type=float, nargs=2, metavar=("XMIN", "XMAX"))
    ap.add_argument("--panel", help="Layout Editor panel name (default: HART Railroad)")
    ap.add_argument("--curves", action="store_true", help="draw Bezier and arc track as curves, not chords")
    ap.add_argument(
        "--labels",
        action="store_true",
        help="draw the panel as Layout Editor shows it: its labels, shapes and single crossovers",
    )
    ap.add_argument("--scale", type=positive, help="image pixels per panel pixel (1 draws the panel at 100%% zoom)")
    ap.add_argument(
        "--kinds",
        type=Path,
        nargs="?",
        const=KINDS_FILE,
        metavar="SIGNALS_JSON",
        help="colour mast icons by kind (field, virtual, planned) from a schematic signals file "
        "(default: signals.json, its --kinds-sheet section)",
    )
    ap.add_argument(
        "--kinds-sheet",
        metavar="SHEET",
        help=f"the section of a sectioned signals file to read (default: {KINDS_SHEET}); "
        "refused for a plain signals file",
    )
    args = ap.parse_args(argv)
    if args.all_views:
        given = [
            flag
            for flag, value in (
                ("out", args.out),
                ("--title", args.title),
                ("--subtitle", args.subtitle),
                ("--xwin", args.xwin),
            )
            if value is not None
        ]
        if given:
            ap.error(f"--all-views draws each view with its own title and window: drop {', '.join(given)}")
    elif not args.out:
        ap.error("out PNG path required unless --all-views is used")
    try:
        draw(args)
    except (OSError, ET.ParseError, RenderError, MastKindsError) as exc:
        print(f"render_le_layout: {exc}", file=sys.stderr)
        return 1
    return 0


def draw(args: argparse.Namespace) -> None:
    """Draw what the parsed arguments ask: every VIEWS view, or one view to `out`."""
    root = ET.parse(args.src).getroot()
    if args.all_views:
        geometry, decor = read_panel(args, root, args.panel)
        # the lowest level's panel holds the track the named views show, without the levels under it on the full panel
        level = (geometry, decor) if args.panel else read_panel(args, root, bands.panel_names()[0])
        for key, view in VIEWS.items():
            if view.switches:
                geometry, decor = level
            render_view(
                geometry,
                args.all_views / f"hart_ctc_{key}.png",
                view.title,
                view_subtitle(view, geometry),
                view_opts(*view_window(view, geometry), decor, args.scale),
            )
        return
    geometry, decor = read_panel(args, root, args.panel)
    xmin = args.xwin[0] if args.xwin else None
    xmax = args.xwin[1] if args.xwin else None
    render_view(
        geometry,
        args.out,
        args.title or DEFAULT_TITLE,
        args.subtitle or "",
        view_opts(xmin, xmax, decor, args.scale),
    )


def read_panel(args: argparse.Namespace, root: ET.Element, panel: str | None) -> tuple[Geometry, Decor | None]:
    """The panel's geometry, its masts coloured by --kinds, and with --labels its own labels and shapes."""
    geometry = load_geometry(args.src, panel, args.curves, root)
    signals = geometry[4]
    if args.kinds:
        kinds = mast_kinds(args.kinds, args.kinds_sheet)
        unlisted = sorted(s["name"] for s in signals if s["name"] not in kinds)
        if unlisted:
            print(f"--kinds: not in {args.kinds.name}, drawn grey: {', '.join(unlisted)}")
        for s in signals:
            s["kind"] = kinds.get(s["name"])
    return geometry, load_decor(args.src, panel, root) if args.labels else None


if __name__ == "__main__":
    sys.exit(main())
