#!/usr/bin/env hart-python
"""Build the Layout Editor panel of all three levels that looks like the schematic (C3, ADR-023).

    python3 jmri/build/schematic/build_layout_le.py   # build in memory and print what the panel holds

The build is a library: jmri/build/schematic/build_tables.py calls build(as_live=True) and writes
jmri/layouts/hart/output/tables.xml from it. This command writes no file. The trial copies beside the tables
(output/trial/tables_cutover.xml and tables_cutover_staging.xml), their fingerprints and the staging guard are
retired: the live panel is approved, and approval.py's `le-panel` fingerprint of the
"HART Railroad" panel in tables.xml is the one approval check. The viewing trials (tables_layout.xml,
tables_layout_staging.xml) are retired; build() without as_live stops and says so.

One input path. Every level is drawn from its device map: the lower level
from the level 1 rows of the device master, stations.csv (its desk areas) and masts.csv (device_map_as_built_reader.load: each switch's
turnout and OS block, each track's blocks in order by the drawing's keys, each switch's normal leg from
switches.csv, its turnout ident from the same file), main and upper from the rest of the device master and
masts.csv's other rows (level_names, level_masts). The panel's own icons and labels, and its attributes, are
panel_items.json (panel_items.py): the status cluster panel_status.py drives, the frame captions, the helix
destination labels and the backdrop, each tied to the lower level track. The occupancy lamps and station clusters are
parked with the Dispatcher System (jmri/layouts/hart/parked/lower_panel_lamps.json); Entry/Exit sensors are not
bound (parked). The build reads no panel in the tables: only the schematic, those files and the tables' beans.

Three levels. All three bands are drawn at one grid from the page's preferences: across, the plugin's cell times
le_stretch's factor; down, le_row (no fitting: the panel is larger than the window, the page's le_window, which
stays as it is; zoom to fit). The plugin's check_stretch stops the build when the panel's shape drifts from the
window's, naming the factor that would fit. Each band's labels are placed in rounds of their own (the plugin's
labels_by_band), the lower level against the left edge (the plugin's band_align). The gaps between the levels are an
input, preferences.json[main_upper]'s le_gaps, so the panel is drawn once and its drawing never depends on what the
plugin's cache holds. The build checks them: each level's title must stand le_title_clear px below everything the
level above holds (for the lower level, the panel items too: its status cluster stands in the gap; le_title_room more
for a band it names; the plugin's band_lows and title_gap). When they do not, the build draws again at the gaps the last
drawing wants until they hold, then stops and names them: set le_gaps to them, and the new look goes to panel
approval. The
lower level helix tracks run on to the main level, so their end bumpers become anchors, inside one block: each helix
track is one block from the lower level up the helix, Track Helix Outer and Track Helix Inner, bound to
the device map's sensor of that helix track (the base: hartlib.layout.tables_build.master_beans). Main
and upper take the device map's names (device_names; a crossover's two halves are one turnout, drawn as one single
crossover on one level, or as two Layout Editor turnouts on one turnout for 127 and 131, whose halves stand on two
levels, and for 121 and 125, whose halves the plan joins leg C to leg B; each half is closed on the leg away from its
other half), on the beans the device master's rows give them (each row's jmri_name: today internal, each block bound
to its virtual occupancy sensor, which the startup LogixNG sets clear when the tables load); their track names are the device
map's block names without "Track ", left out where there is no room (names_last); one block contents icon per block at
12 px (the lower level keeps 13; preferences.json[main_upper]'s le_band_labels).

Parked features (hartlib.layout.parked, PARKED). The three-level build's Entry/Exit, Dispatcher System
and USS CTC elements are left out (parked.split); their live data is the snapshot in
jmri/layouts/hart/parked/tables_parked.xml. The released tables are this build with its Signal Mast Logic from
stock discovery in a sandbox (jmri/layouts/hart/parked/README.md).

The tables it builds on (ADR-029, R9c): the generator's base (hartlib.layout.tables_build.base), the template
(data/tables_template.xml) with every level's beans of the device master, never the live
tables.xml, which is an output (jmri/build/schematic/build_tables.py writes it from this build, the discovered Signal Mast
Logic and the template). The base holds no panel and no Signal Mast Logic; the build adds no bean, only the panel after
the template's sections, once it has checked that every name the panel binds is a bean of the base (check_bound) and
that the main and upper blocks drawn are numbered as block_numbering.csv says (check_level_blocks).

The lower level. The panel is the "HART Railroad" panel under panel_items.json's attributes, sized by the le_window and
opening at 0, 0. The lower level's turnouts keep their switches.csv idents; anchors, end bumpers and segments take
generated idents, which masts.csv names them by block, not by ident. Every lower level mast goes in the one slot whose
facing and protected blocks and kind of slot are its own (masts.csv; the plugin's slots.py holds JMRI's rules), its icon
on the right-hand side of the train it governs, hidden for a virtual mast; schematic.mast_check (one check for every level's
masts) stops on a mast two slots would fit, one JMRI does not resolve to its blocks, or one on another turnout than its
switch's. The lower level's helix joins carry the next level's block ("joins": "other"), the same helix block, so the
join is no block boundary and no mast stands there. The panel carries the hidden generated-panel label
(hartlib.layout.tables.GENERATED_PANEL_MARKER): the build starts only from tables that hold it, and the Stage 1 repairs
of the parked Dispatcher System run only on a panel that holds it.

The plugin is the pinned submodule, or SCHEMATIC_PLUGIN (as publish_draft.py).
"""

from __future__ import annotations

import argparse
import contextlib
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import helix_labels  # noqa: E402
import panel_items  # noqa: E402  the panel's fixed items and attributes (panel_items.json)
import publish_draft as pd  # noqa: E402  DATA, GRAPHS, INPUTS, hartlib paths and the pinned plugin
import device_map_as_built_reader as sdm  # noqa: E402  the lower level device map
from hartlib.layout import parked  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402
from hartlib.layout import tables, tables_build  # noqa: E402
from hartlib.layout.level_masts import PATH as MASTS  # noqa: E402  masts.csv
from schematic import mast_check  # noqa: E402

# The build's parts: their names are re-exported below, so callers and tests read them here. Patch a name in the module that calls it (le_names.placeholder_names).
from le_common import (  # noqa: E402,F401  re-exported: callers and tests read them here
    lower_level_switches,
    DEVICE_MAP,
    BLOCK_SYS,
    LAYOUT_BLOCK_FIRST,
    BuildError,
    plugin,
    schematic,
    slots_module,
    band_key,
    bare,
    read_csv,
    LOWER_LEVELS,
    band_levels,
    base_bands,
    base_band,
    base_keys,
    find_band,
    le_band_align,
    le_station_labels,
    le_station_side,
    le_stations_by_hand,
)
from le_names import (  # noqa: E402,F401  re-exported: callers and tests read them here
    crossover_strands,
    lower_level_lengths,
    MASTS,
    read_level_masts,
    lcos_rule,
    lcos_named,
    level_masts,
    placeholder_names,
    device_names,
    level_names,
    shared_turnouts,
    named_bands,
)
from le_checks import (  # noqa: E402,F401  re-exported: callers and tests read them here
    mast_turnouts,
)
from le_tables import (  # noqa: E402,F401  re-exported: callers and tests read them here
    NUMBERING,
    load_numbering,
    numbering,
    block_sort,
    RETIRED_TURNOUT_PREFIX,
    retire_yard_ladder,
    place,
    canon,
    level_bean_names,
    is_level_bean,
    numbered_blocks,
    level_block_beans,
    band_blocks,
    check_level_blocks,
    check_bound,
    bean_names,
    drawn_blocks,
)

PANEL_ITEMS = panel_items.ITEMS  # the panel's own items (hartlib.layout.hand_lists.PANEL_ITEMS)
RETIRED_TRIAL = "the viewing trials (tables_layout.xml, tables_layout_staging.xml) are retired: build with as_live=True"

# The window the panel opens in at 100% zoom (the page's le_window, derived from preferences.json[main_upper]'s
# host_screen by host_screen.py, as the CATS desks' window is) and the rows the lower level is drawn at (le_row, set
# there) are read through the plugin (le.window, le.row); their notes there say why.
# The three-level panel's grid: preferences.json[main_upper]'s le_stretch factor across the plugin's cell, rows at
# le_row (grid(); the plugin's stretched and check_stretch). The geometry knobs of the Layout Editor drawing (le_shift, le_longer_straights,
# le_crossover_angle, le_mast_room, le_name_room, le_title_clear,
# le_stretch, le_window, le_row, and the label options: the lower level's le_labels extra_steps, extra_follow and
# name_columns, preferences.json[main_upper]'s page-wide le_labels and each level's le_band_labels) are layer 3
# preferences the plugin reads (schematic/le_prefs.py, schematic/le_labels.py). Crossovers 101 and 103, one
# three-way part in the plan, are drawn tight and split by the plugin's rule (schematic-maps 0.1.48), not a
# preference.
# The features parked out of the three-level panel into jmri/layouts/hart/parked/tables_parked.xml
# (hartlib.layout.parked): Entry/Exit, the stock Dispatcher System and the USS CTC machine. Unpark one by taking
# it out of hartlib.layout.parked.PARKED and rebuilding.
PARKED = parked.PARKED


BASE_NAME = "the generated base (data/tables_template.xml and the device master)"


def base_tables() -> bytes:
    """The tables a build draws on: hartlib.layout.tables_build.base, the template with every level's beans of the device
    master. BuildError on anything that stops it, naming the file."""
    try:
        return tables_build.base().tobytes()
    except (tables_build.TablesBuildError, tables_build.devices.DevicesError) as exc:
        raise BuildError(f"tables base: {exc}") from exc


class LeBuild(NamedTuple):
    """What build() returns. Callers unpack it as (data, P, names, bands) or read it by field."""

    data: bytes  # the base tables with the panel added
    panel: Any  # the plugin's Panel (schematic/le.py, loaded from the plugin's path: untyped here)
    names: dict[str, dict[str, Any]]  # {band key: the names the plugin draws that band under}
    bands: list[Any]  # the plugin's bands as drawn, each (title, band, options)


def build(
    bands: list[Any] | None = None,
    as_live: bool = False,
    page: dict[str, Any] | None = None,
    base_data: bytes | None = None,
) -> LeBuild:
    """The panel added to the base tables: every band, the lower level under the lower level device map's names
    (device_map_as_built_reader.load), main and upper under the device master's (level_names), drawn at the three-level grid
    (module text). `as_live`: the base (base_tables; module text) with the panel added, under panel_items.json's name
    and attributes; it must be given: without it (the viewing trials, retired) the build stops. Nothing is read from
    a panel in the tables. `base_data`: base_tables() already built."""
    if not as_live:
        raise BuildError(RETIRED_TRIAL)
    items = _load_items()
    _sheet, le_mod, core = plugin()
    bands, page = _sheet_inputs(bands, page)
    fit, lower_level_row = _window(page, le_mod, core)
    bands = _drawn(bands, page, le_mod, core)
    # The build reads no panel and no live tables: it draws on the generator's base (module text)
    if base_data is None:
        base_data = base_tables()
    lower_level, levels_of = _lower_level_band(bands)
    # whether the drawing holds a level other than the lower level, whose names and masts come from the device master
    adds = any(lv not in LOWER_LEVELS for lv in levels_of)
    doc = tables.loads(base_data)
    root = doc.root
    if root.find("LayoutEditor") is not None:
        raise BuildError(f"{BASE_NAME} holds a Layout Editor panel; the build adds the one panel")
    d = _Drawing(le_mod, core, page, fit, lower_level_row)
    named = _names(bands, lower_level, adds, d)
    base_ix = {i for i, lv in enumerate(levels_of) if lv in LOWER_LEVELS}  # a hidden join has band None: in none
    P = _draw_three_levels(bands, named.names, lower_level, d, _Items(items, base_ix))
    try:
        helix_labels.panel(le_mod, P, bands, pd.DATA)
    except helix_labels.HelixLabelError as exc:
        raise BuildError(f"helix labels: {exc}") from exc
    _check_drawn(root, P, named, base_ix, le_mod)
    _add_panel(root, P, items, base_ix, d)
    _finish_three_levels(root, P, d)
    return LeBuild(doc.tobytes(), P, named.names, bands)


def _load_items() -> Any:
    """panel_items.json read (panel_items.load; its own record type); BuildError naming it on a bad file."""
    try:
        return panel_items.load(PANEL_ITEMS)
    except panel_items.ItemsError as exc:
        raise BuildError(f"panel items: {exc}") from exc


def _sheet_inputs(bands: list[Any] | None, page: dict[str, Any] | None) -> tuple[list[Any], dict[str, Any]]:
    """(bands, page options): the solved sheet's (schematic()) for whichever is not given."""
    if bands is None:
        bands, solved_page = schematic()
    else:
        solved_page = schematic()[1]
    return bands, solved_page if page is None else page


def _window(page: Mapping[str, Any], le_mod: Any, core: Any) -> tuple[Any, Any]:
    """(the le_window, the lower level's le_row) from the page's preferences, read through the plugin (le.window,
    le.row). BuildError when the page holds no le_row or le_labels, or the plugin rejects them."""
    if "le_row" not in page:  # le.row falls back to the plugin's rows: HART's lower level rows are a preference
        raise BuildError("the page's preferences (preferences.json[main_upper]) hold no le_row")
    # the plugin's defaults would draw every switch number unprefixed, the lower level's too
    if "le_labels" not in page:
        raise BuildError("the page's preferences (preferences.json[main_upper]) hold no le_labels")
    try:
        return le_mod.window(page), le_mod.row(page)
    except core.SchematicError as exc:
        raise BuildError(f"schematic le: {exc}") from exc


def _drawn(bands: list[Any], page: Mapping[str, Any], le_mod: Any, core: Any) -> list[Any]:
    """The bands as the Layout Editor draws them (the preferences' le_shift, le_longer_straights), so the names are
    read off the bands drawn, before named_bands relabels a crossover's halves; then the station names the labeller
    prints: each sheet's le_nested_station_labels (preferences.json[lower]: false, so a desk area nested in
    another station, none today, is named on the drawings but not on the panel), less those panel_items.json names
    (le_stations_by_hand), each on its le_station_side."""
    try:
        drawn = le_mod.drawn_bands(bands, page)
    except core.SchematicError as exc:
        raise BuildError(f"schematic le: {exc}") from exc
    return le_station_side(le_stations_by_hand(le_station_labels(drawn)))


def _lower_level_band(bands: list[Any]) -> tuple[str, list[Any]]:
    """(the lower level band's key, each band's level). One band of the lower level (LOWER_LEVELS), drawn first: the
    lower level band, which the lower level device map names (device_map_as_built_reader.load reads that band, found by
    its level) and every other level is drawn under; its key is the plugin's key for the names and options given for
    it."""
    levels_of = band_levels(bands)
    if base_bands(bands) != [0]:
        raise BuildError(
            f"the schematic must draw one band of level {', '.join(map(str, sorted(LOWER_LEVELS)))} "
            f"(the lower level), first; its bands are "
            + ", ".join(f"{t!r} (level {lv})" for (t, _b, _o), lv in zip(bands, levels_of))
        )
    return band_key(bands[base_band(bands)][0]), levels_of


class _Drawing(NamedTuple):
    le_mod: Any
    core: Any
    page: dict[str, Any]
    fit: Any
    lower_level_row: Any


class _Names(NamedTuple):
    names: dict[str, dict[str, Any]]
    level_rows: list[Any]
    skip: Any
    adds: bool


class _Items(NamedTuple):
    data: Any
    base_ix: set[int]


def _names(bands: list[Any], lower_level: str, adds: bool, d: _Drawing) -> _Names:
    """(names by band key, masts.csv's main and upper rows, the lower level band's keys). Main and upper from the device
    master and masts.csv; the lower level from the lower level device map (device_map_as_built_reader.load of the lower
    level band)."""
    names, _lengths = level_names(bands, d.le_mod, page=d.page) if adds else ({}, {})
    level_rows = read_level_masts() if adds else []
    skip = base_keys(bands)  # the lower level band's: its names are the lower level device map's
    shared_turnouts(names, skip)
    try:
        names[lower_level] = sdm.load(bands[0][1])
    except sdm.LowerLevelMapError as exc:
        raise BuildError(f"lower level device map: {exc}") from exc
    if adds:  # after the lower level's names: a helix intermediate protects a lower level track
        level_masts(names, level_rows, skip)
        names[lower_level]["joins"] = (
            "other"  # the lower level's helix ends join the next level: no block boundary there
        )
    names[lower_level]["lengths"] = lower_level_lengths(names[lower_level])
    return _Names(names, level_rows, skip, adds)


def grid(page: Mapping[str, Any], le_mod: Any) -> tuple[tuple[float, float], float]:
    # why: le_stretch's factor across the plugin's cell, rows at le_row; check_stretch holds the shape to le_window
    return le_mod.stretched((1.0, 1.0), page)


def _draw_three_levels(
    bands: list[Any], names: dict[str, dict[str, Any]], lower_level: str, d: _Drawing, items: _Items
) -> Any:
    """Every band at the three-level grid (grid()), no fitting. Each band against the edge its sheet's le_band_align
    gives (preferences.json[lower]: the lower level against the left edge); its labels placed in rounds of their own,
    top band first (labels_by_band); and the gaps between the levels the page's le_gaps (module text). Every crossover
    at its level's le_crossover_angle."""
    le_mod, core, page, _fit, lower_level_row = d
    if page.get("band_align"):
        raise BuildError(
            "the schematic's page options hold band_align, which the published sheet would "
            "read too; set the Layout Editor panel's in a sheet's preferences section as "
            "le_band_align ({level: side})"
        )
    try:
        scale, stretch = grid(page, le_mod)
        drawn = named_bands(bands, names)

        clear = page.get("le_title_clear")
        pinned = pinned_gaps(page, len(drawn), clear)
        # why: the plugin draws once at the given gaps; with le_title_clear in the page it would draw again to settle them
        plain = {k: v for k, v in page.items() if k not in ("le_title_clear", GAPS_KEY)}

        def draw(gaps: list[float]) -> Any:
            return le_mod.panel(
                drawn,
                names,
                cell=le_mod.CELL * scale[0],
                row=lower_level_row * scale[1],
                page=dict(plain, band_align=le_band_align(bands)),
                labels_by_band=True,
                gap=list(gaps),
            )

        room = title_room(drawn, page)

        def wanted(P: Any) -> list[float]:
            # why: the gaps that put each title le_title_clear px under all the band above holds, the lower level's
            # items included
            low = le_mod.band_lows(P, len(drawn) - 1)
            below = {lower_level: _items_below(P, items, d)}
            for bi, px in room.items():  # the band above bi ends px lower: bi's title moves down by px
                above = band_key(drawn[bi - 1][0])
                below[above] = max(low[bi - 1], below.get(above, low[bi - 1])) + px
            return [le_mod.title_gap(lw, clear, below.get(band_key(drawn[bi][0]))) for bi, lw in enumerate(low)]

        P = settle(draw, wanted, pinned, [le_mod.BAND_GAP] * (len(drawn) - 1))
    except core.SchematicError as exc:
        raise BuildError(f"schematic le: {exc}") from exc
    P.gaps = list(pinned)
    P.scale, P.fit, P.stretch = scale, None, stretch
    return P


GAPS_KEY = "le_gaps"
GAP_ROUNDS = 6


def pinned_gaps(page: Mapping[str, Any], n: int, clear: Any) -> list[float] | None:
    """The page's le_gaps (whole px, top first), None when not set; BuildError on a bad value or no le_title_clear."""
    gaps = page.get(GAPS_KEY)
    if clear is None:
        if gaps is not None:
            raise BuildError(f"{GAPS_KEY} is set and le_title_clear is not: le_title_clear checks the gaps")
        raise BuildError(f"the page's preferences hold no le_title_clear, which sets the gaps ({GAPS_KEY})")
    if isinstance(clear, bool) or not isinstance(clear, (int, float)) or not clear >= 0:
        raise BuildError(f"le_title_clear must be a number of px, 0 or more, not {clear!r}")
    if gaps is None:
        return None
    if (
        not isinstance(gaps, list)
        or len(gaps) != n - 1
        or not all(isinstance(g, int) and not isinstance(g, bool) and g >= 0 for g in gaps)
    ):
        raise BuildError(f"{GAPS_KEY} must be {n - 1} whole numbers of px, 0 or more (top first), not {gaps!r}")
    return gaps


def settle(draw: Any, wanted: Any, pinned: list[float] | None, start: list[float]) -> Any:
    """draw(pinned) when wanted() of it is `pinned`; else BuildError naming the gaps that hold (module text)."""
    gaps, tried = list(pinned if pinned is not None else start), []
    for _ in range(GAP_ROUNDS):
        P = draw(gaps)
        want = wanted(P)
        if want == gaps:
            if gaps == pinned:
                return P
            was = f"is {pinned}" if pinned is not None else "is not set"
            raise BuildError(
                f"preferences.json[main_upper] {GAPS_KEY} {was}; the panel now settles at {want} (each level's title "
                f"le_title_clear px below the level above, le_title_room more where it says). Set "
                f'"{GAPS_KEY}": {want}: the panel\'s look changes, so it goes to the owner through panel approval'
            )
        tried.append(gaps)
        gaps = want
    raise BuildError(f"{GAPS_KEY}: the gaps between the levels do not settle in {GAP_ROUNDS} drawings (tried {tried})")


def _items_below(P: Any, items: _Items, d: _Drawing) -> float:
    # why: px from the lower level band's box down to the lowest item's bottom, the items placed as _add_panel places
    # them
    placed = _place_items(_panel_element(P, items.data, d), P, items.data, items.base_ix, d)
    return placed["bottom"] - P.band_boxes[0][3]


def _panel_element(P: Any, items: Any, d: _Drawing) -> ET.Element:
    try:
        attrs, options = panel_items.panel_attributes(items)
    except panel_items.ItemsError as exc:
        raise BuildError(f"panel items: {exc}") from exc
    return d.le_mod.to_xml(P, tables.MAIN_PANEL_NAME, attrs, options)


def _place_items(panel_el: ET.Element, P: Any, items: Any, base_ix: set[int], d: _Drawing) -> dict[str, Any]:
    window = panel_items.Window(d.fit, d.le_mod.CHROME)
    frame = {P.name(o["ident"]) for o in P.segments + P.turnouts if o["band"] in base_ix}
    try:
        placed = panel_items.place(panel_el, items, panel_items.Readers(d.le_mod, slots_module()), window, frame)
    except panel_items.ItemsError as exc:
        raise BuildError(f"panel items: {exc}") from exc
    if placed["bottom"] is None:
        raise BuildError(
            f"{core_paths.rel(PANEL_ITEMS)} places no sized item, so the level below has no bottom to keep clear of"
        )
    return placed


def title_room(bands: Sequence[Any], page: Mapping[str, Any]) -> dict[int, float]:
    """{band index: px}: the page's le_title_room ({band key: px}), the more room a band's title gets below the band
    above it on the three-level panel than le_title_clear gives every title. BuildError for a key that is no band
    drawn after the first, or px that is not a number more than 0."""
    given = page.get("le_title_room") or {}
    if not isinstance(given, dict):
        raise BuildError(f"le_title_room must be an object of band: px, not {given!r}")
    keys = [band_key(t) for t, _b, _o in bands]
    out: dict[int, float] = {}
    for key, px in given.items():
        if key not in keys[1:]:
            raise BuildError(f"le_title_room names {key!r}, which is no band below another ({', '.join(keys[1:])})")
        if isinstance(px, bool) or not isinstance(px, (int, float)) or px <= 0:
            raise BuildError(f"le_title_room {key}: {px!r} is not a number of px more than 0")
        out[keys.index(key)] = float(px)
    return out


def _check_drawn(root: ET.Element, P: Any, named: _Names, base_ix: set[int], le_mod: Any) -> None:
    """Every level's masts, each in the one slot its blocks fit, on its switch's turnout (one check for all levels);
    the main and upper blocks drawn checked against block_numbering.csv; then each name the panel binds is a bean of
    the base (hartlib.layout.tables_build.base, from the device master). Sets P.mast_notes."""
    names, level_rows, skip, adds = named
    masts = {k: v.get("masts", []) for k, v in names.items()}
    try:
        P.mast_notes = mast_check.check_unplaced(P)
        mast_check.check_masts(le_mod.to_xml(P, "check"), masts, mast_turnouts(level_rows), MASTS.name)
    except le_mod.SchematicError as exc:
        raise BuildError(str(exc)) from exc
    if adds:
        check_level_blocks(root, P, skip, names)
    check_bound(root, P, names, skip, base_ix, BASE_NAME)


def _add_panel(root: ET.Element, P: Any, items: Any, base_ix: set[int], d: _Drawing) -> None:
    """The panel element, with the panel's own items by rule (panel_items.json) tied to the lower level track (by the
    lower level band's own track: a helix block runs on up a level), so they stand where the lower level drawing has
    them on three levels too, and the generated-panel marker, placed after the template's last section. Sets P.items."""
    le_mod, fit = d.le_mod, d.fit
    panel_el = _panel_element(P, items, d)
    P.items = _place_items(panel_el, P, items, base_ix, d)
    # a panel larger than its window (the three-level grid is wider and taller) scrolls both ways, so nothing on it
    # is out of reach at 100% zoom
    w, h = P.items["size"]
    if w + le_mod.CHROME[0] > fit[0] or h + le_mod.CHROME[1] > fit[1]:
        panel_el.set("scrollable", "both")
    # the marker that tells the build and the Stage 1 repairs the panel is a generated one
    opts = panel_el.find("layoutTrackDrawingOptions")
    panel_el.insert(list(panel_el).index(opts) + 1 if opts is not None else 0, tables.generated_marker_label())
    place(root, [panel_el], 1)  # after the template's last section


def _finish_three_levels(root: ET.Element, P: Any, d: _Drawing) -> None:
    """The three-level panel's last steps: its size against the window (the plugin's check_stretch), the parked
    features (PARKED) moved out to the parked file (P.parked_doc) and the yard ladder retired (P.retired)."""
    try:
        d.le_mod.check_stretch(P.items["size"], d.fit, d.page)
    except d.core.SchematicError as exc:
        raise BuildError(f"schematic le: {exc}") from exc
    try:
        P.parked_doc = parked.split(root, PARKED)
    except parked.ParkError as exc:
        raise BuildError(f"parking: {exc}") from exc
    P.retired = retire_yard_ladder(root)


def main(argv: Sequence[str] | None = None) -> int:
    """The command. Once its arguments pass, the plugin's cache is on (publish_draft.cache_on) for the solve and the
    Layout Editor panels, so a run whose inputs and plugin code are unchanged draws nothing again."""
    with contextlib.ExitStack() as cached:
        return run(argv, cached)


def run(argv: Sequence[str] | None, cached: contextlib.ExitStack) -> int:
    """Build in memory and print what the panel holds; write nothing (build_tables.py writes tables.xml)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.parse_args(argv)
    cached.enter_context(pd.cache_on())
    try:
        _data, P, _names, _bands = build(as_live=True)
    except BuildError as exc:
        print(f"ERROR: {exc}")
        return 1
    _, le_mod, _ = plugin()
    print(f"panel {tables.MAIN_PANEL_NAME!r}: {le_mod.summary(P)}")
    print(
        f"  built on {BASE_NAME}; nothing written (jmri/build/schematic/build_tables.py writes "
        f"{core_paths.rel(paths.REPO_TABLES_XML)})"
    )
    if isinstance(getattr(P, "parked_doc", None), ET.Element):
        print(
            f"parked ({', '.join(sorted(PARKED))}), left out, kept in {core_paths.rel(parked.PARKED_XML)} (the live "
            "snapshot): "
            + "; ".join(
                f"{f}: " + (", ".join(f"{v} {k}" for k, v in sorted(c.items())) or "none")
                for f, c in parked.counts(P.parked_doc).items()
            )
        )
    if getattr(P, "retired", None) is not None:
        print(f"yard ladder retired: {P.retired} internal turnouts and routes taken out ({RETIRED_TURNOUT_PREFIX}*)")
    moved = {f"{t}: mast {m}: {why}" for t, m, why in P.moved}  # the plugin's own log line for each
    for line in P.log:
        if line not in moved:
            print(f"  note: {line}")
    for line in P.mast_notes:
        print(f"  mast at a helix join: {line}")
    if isinstance(getattr(P, "items", None), dict):
        print(
            f"  panel items: {P.items['count']} elements from {core_paths.rel(PANEL_ITEMS)}; panel "
            f"{P.items['size'][0]}x{P.items['size'][1]} px"
        )
    if getattr(P, "gaps", None):
        print(
            f"  gaps between the levels: {', '.join(f'{g:g}' for g in P.gaps)} px; grid {P.scale[0]:.4f} x "
            f"{P.scale[1]:.4f} (le_stretch factor {P.stretch})"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
