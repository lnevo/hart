"""build_cats_panel.py's look step on the plugin's finished panel (cats.panel, before it is written): a band stood
right of the margin, the "HELIX TO" labels left off a level, and where the station names and helix coils go. The
station names and their switches are the sheet's own (the plugin's stations.entries)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from types import MappingProxyType, ModuleType
from typing import Any, NamedTuple

from hartlib.layout import layer_files

from cats_panel_bound import Band, Bands
from cats_panel_facts import CatsPanelError
from helix_labels import HELIX_TO

Cell = tuple[int, int]  # a desk cell: (column, row)

NAME_REACH = 3  # cells a name may move along its track to clear a helix coil
END_GAP_PX, END_REACH = 5, 4  # the least clear space between a track end or coil and its label; cells it may stand off
END_FONT = "FONT_LABEL"  # a helix tag's type, the switch numbers'
LINK_TO = ": TO "  # how the plugin words a connector's end label (cats.panel's end_labels)


class Look(NamedTuple):
    """preferences.json's desk look: cells right by band (its title's first word), the bands with no HELIX TO, the
    cells each band's helix tracks (by tag) and connector tracks run on, the empty columns at the left, the cells a
    helix track's name (by tag) moves toward its coil, and the LOC_NAME a band's connector labels take in the cell past
    the track end (else the nearest clear spot)."""

    shift: Mapping[str, int]
    no_helix_to: frozenset[int]
    helix_run: Mapping[int, Mapping[str, int]] = MappingProxyType({})
    link_run: Mapping[str, int] = MappingProxyType({})
    left_columns: int = 0
    helix_name: Mapping[int, Mapping[str, int]] = MappingProxyType({})
    link_label: Mapping[str, str] = MappingProxyType({})


class Spot(NamedTuple):
    """Where a station's name goes: centred on column `centre` in `row`, else a row further out (`away`, -1 or 1)."""

    name: str
    centre: float
    row: int
    away: int


class Marks(NamedTuple):
    stations: tuple[Spot, ...] = ()
    coils: tuple[Cell, ...] = ()
    left_columns: int = 0


NO_LOOK = Look({}, frozenset())


def read_look(data: Path, bands: Bands, bound_bi: int) -> Look:
    """The look `data`'s preferences.json asks for; CatsPanelError on a shift or run for a band or a helix tag that
    is not drawn."""
    whole = layer_files.read_file("preferences", data)
    page = whole["main_upper"]
    band_keys = (layer_files.DESK_BAND_SHIFT, layer_files.DESK_LINK_RUN, layer_files.DESK_LINK_LABEL)
    shift, link_run, link_label = (page.get(key, {}) for key in band_keys)
    for key in band_keys:
        unknown = sorted(set(page.get(key, {})) - {title.split()[0] for title, _, _ in bands})
        if unknown:
            raise CatsPanelError(f"preferences.json: {key} names no band {', '.join(unknown)}")
    name = {bi: "staging" if bi == bound_bi else "main_upper" for bi in range(len(bands))}
    section = {bi: whole[n] for bi, n in name.items()}
    for n in sorted(set(name.values())):
        drawn = {tag for bi, (_, band, _) in enumerate(bands) if name[bi] == n for tag in helix_ends(bi, band).values()}
        for key in (layer_files.DESK_HELIX_RUN, layer_files.DESK_HELIX_NAME):
            unknown = sorted(set(whole[n].get(key, {})) - drawn)
            if unknown:
                raise CatsPanelError(f"preferences.json: {n} {key} names no tag {', '.join(unknown)}")
    return Look(
        shift,
        frozenset(bi for bi, s in section.items() if s.get(layer_files.DESK_HELIX_TO_LABELS) is False),
        {bi: s.get(layer_files.DESK_HELIX_RUN, {}) for bi, s in section.items()},
        link_run,
        page.get(layer_files.DESK_LEFT_COLUMNS, 0),
        {bi: s.get(layer_files.DESK_HELIX_NAME, {}) for bi, s in section.items()},
        link_label,
    )


def band_cells(cats: ModuleType, P: Any, bi: int) -> set[Cell]:
    return {cell for cell, tracks in P.cells.items() if any(cats.band_of(P, key) == bi for key in tracks.values())}


def band_labels(P: Any, cells: Collection[Cell]) -> list[Cell]:
    """The cells of the labels on and beside a band's rows, its title left out."""
    rows = [y for _, y in cells]
    return [
        c for c, (_, _, font) in P.labels.items() if min(rows) - 1 <= c[1] <= max(rows) + 1 and font != "FONT_TITLE"
    ]


def shift_band(P: Any, cells: Collection[Cell], by: int) -> None:
    """Move a band's `cells` and its labels, but not its title, `by` columns right (left below 0) on panel `P`.
    CatsPanelError when that takes track past the left margin."""
    mine = set(cells)
    if min(x for x, _ in mine) + by < 1:
        raise CatsPanelError(f"preferences.json: {layer_files.DESK_BAND_SHIFT} {by} puts track past the left margin")
    _move(P, mine, band_labels(P, mine), by)


def _move(P: Any, mine: Collection[Cell], labels: Iterable[Cell], by: int) -> None:
    """Move the cells `mine` and the `labels` in those cells `by` columns right on panel `P`."""
    cell = lambda c: (c[0] + by, c[1]) if c in mine else c
    edge = lambda k: (cell(k[0]), k[1])
    moving = {c: (c[0] + by, c[1]) for c in labels}
    P.labels = {moving.get(c, c): label for c, label in P.labels.items()}
    P.cells = defaultdict(dict, {cell(c): tracks for c, tracks in P.cells.items()})
    P.crossings = {edge(k) for k in P.crossings}
    P.shared = {edge(k): edge(v) for k, v in P.shared.items()}
    for name in ("points", "route_io", "signals"):
        setattr(P, name, {edge(k): v for k, v in getattr(P, name).items()})


def clear(cats: ModuleType, P: Any, cell: Cell, loc: str, text: str, font: str) -> bool:
    """True when label `text` at `loc` of the free `cell` covers no track, mast or other label."""
    if cell in P.labels:
        return False
    box = cats.text_box(cell, loc, text, font)
    taken = [cats.text_box(c, at, t, f) for c, (t, at, f) in P.labels.items() if t != text]
    return (
        box[0] >= cats.GRID_PX
        and not any(cats.crosses(box, line) for line in cats.track_lines(P))
        and not any(cats.overlaps(box, other) for other in [*taken, *cats.signal_boxes(P)])
    )


def label_beside(cats: ModuleType, P: Any, cell: Cell, edge: str, text: str, font: str) -> None:
    """Write `text` in the row of `cell`, past its `edge`, in the clear spot nearest to it that leaves END_GAP_PX.
    CatsPanelError when none is clear within END_REACH cells."""
    out = 1 if edge == "RIGHT" else -1
    side = (cell[0] + (edge == "RIGHT")) * cats.GRID_PX
    spots = []
    for k in range(1, END_REACH + 1):
        for loc in ("LEFTCENT", "CENT", "RIGHTCENT"):
            at = (cell[0] + k * out, cell[1])
            box = cats.text_box(at, loc, text, font)
            gap = box[0] - side if edge == "RIGHT" else side - box[2]
            if gap >= END_GAP_PX:
                spots.append((gap, at, loc))
    for _, at, loc in sorted(spots):
        if clear(cats, P, at, loc, text, font):
            P.labels[at] = (text, loc, font)
            return
    raise CatsPanelError(f"no clear spot on the desk for the label {text!r} beside {cell}")


def link_ends(cats: ModuleType, P: Any, bi: int, band: Band, run: int = 0, loc: str = "") -> None:
    """Draw the tracks of band `bi` that end at a connector `run` cells longer, each with its label past its end: at
    `loc` of the next cell when given (CatsPanelError when that is not clear), else in the nearest clear spot."""
    cells, helix = band_cells(cats, P, bi), helix_ends(bi, band)
    for cell, edge in sorted(P.shared):
        if cell not in cells or helix.keys() & set(P.cells[cell].values()):
            continue
        named = [c for c in band_labels(P, cells) if LINK_TO in P.labels[c][0]]
        if not named:
            continue
        text, _, font = P.labels.pop(min(named, key=lambda c: (abs(c[0] - cell[0]) + abs(c[1] - cell[1]), c)))
        for _ in range(run):
            cell = run_on(cats, P, cell, edge)
        if not loc:
            label_beside(cats, P, cell, edge, text, font)
            continue
        past, _ = cats.neighbour(cell, edge)
        if past in P.cells or not clear(cats, P, past, loc, text, font):
            raise CatsPanelError(f"the label {text!r} has no clear spot at {loc} of {past}, past its track end")
        P.labels[past] = (text, loc, font)


def run_on(cats: ModuleType, P: Any, cell: Cell, edge: str) -> Cell:
    """Draw the track that leaves the panel at `edge` of `cell` one level cell longer; returns that cell.
    CatsPanelError when the cell is in use."""
    past, _ = cats.neighbour(cell, edge)
    if past in P.cells or past in P.labels:
        raise CatsPanelError(f"the track end at {cell} cannot run on: the next cell {past} is in use")
    [key] = {key for kind, key in P.cells[cell].items() if edge in cats.ENDS[kind]}
    P.cells[past] = {"HORIZONTAL": key}
    moved = lambda k: (past, edge) if k == (cell, edge) else k
    P.shared = {moved(k): moved(v) for k, v in P.shared.items()}
    return past


def name_toward_end(cats: ModuleType, P: Any, end: Cell, edge: str, key: Any, by: int) -> None:
    """Move the name on helix track `key`, the label on its row nearest its `end`, `by` cells toward that end.
    CatsPanelError when the track has no name or the new spot is not clear on the track."""
    mine = [c for c in P.labels if c[1] == end[1] and key in P.cells.get(c, {}).values()]
    if not mine:
        raise CatsPanelError(f"the helix track that ends at {end} has no name to move")
    at = min(mine, key=lambda c: abs(c[0] - end[0]))
    to = (at[0] + (by if edge == "RIGHT" else -by), at[1])
    text, loc, font = P.labels[at]
    if key not in P.cells.get(to, {}).values() or not clear(cats, P, to, loc, text, font):
        raise CatsPanelError(f"the name {text!r} has no clear spot on its track at {to}")
    P.labels[to] = P.labels.pop(at)


def names_off_coil(cats: ModuleType, P: Any, coil: Cell, edge: str) -> None:
    """Move a name over or under a helix track back along it, to the first clear spot, when it reaches the `coil`."""
    g, back = cats.GRID_PX, -1 if edge == "RIGHT" else 1
    box = (coil[0] * g, coil[1] * g, (coil[0] + 1) * g, (coil[1] + 1) * g)
    for at, (text, loc, font) in list(P.labels.items()):
        if at[1] != coil[1] or not cats.overlaps(cats.text_box(at, loc, text, font), box):
            continue
        for k in range(1, NAME_REACH + 1):
            to = (at[0] + k * back, at[1])
            free = clear(cats, P, to, loc, text, font)
            if free and not cats.overlaps(cats.text_box(to, loc, text, font), box):
                P.labels[to] = P.labels.pop(at)
                break
        else:
            raise CatsPanelError(f"the name {text!r} runs into the helix coil at {coil}, with no clear spot beside it")


def helix_ends(bi: int, band: Band) -> dict[Any, str]:
    """{track key: the sheet's tag, "" for none} of the helix tracks on band `bi`."""
    tag = {n: d.get("helix_tag", "") for n, d in band["nodes"].items() if d.get("sub") == "helix"}
    return {
        ("track", f"b{bi}:{sid}"): tag[n]
        for sid, s in band["strands"].items()
        for n in (s["src"][0], s["dst"][0])
        if n in tag
    }


def helix_coils(
    cats: ModuleType,
    P: Any,
    bi: int,
    band: Band,
    run: Mapping[str, int] = MappingProxyType({}),
    name: Mapping[str, int] = MappingProxyType({}),
) -> list[Cell]:
    """The free cell past each helix track's end on band `bi`, the track first drawn as many cells longer as `run`
    gives its tag, its name moved as many cells toward that end as `name` gives it, an end label there moved one cell
    on, and the sheet's tag for the track (H1) past the coil.
    CatsPanelError when track fills the cell or the tag has no clear spot."""
    ends = helix_ends(bi, band)
    out = []
    for cell, edge in sorted(P.shared):
        keys = [key for key in P.cells[cell].values() if key in ends]
        if not keys:
            continue
        tag = ends[keys[0]]
        for _ in range(run.get(tag, 0)):
            cell = run_on(cats, P, cell, edge)
        if name.get(tag):
            name_toward_end(cats, P, cell, edge, keys[0], name[tag])
        past, _ = cats.neighbour(cell, edge)
        if past in P.cells:
            raise CatsPanelError(f"the helix end at {cell} has track in the next cell {past}: no room for its coil")
        if past in P.labels:
            P.labels[(2 * past[0] - cell[0], past[1])] = P.labels.pop(past)
        names_off_coil(cats, P, past, edge)
        if tag:
            label_beside(cats, P, past, edge, tag, END_FONT)
        out.append(past)
    return out


def arrange(cats: ModuleType, P: Any, bands: Bands, look: Look) -> tuple[Cell, ...]:
    """Give panel `P` the desk `look`; returns the cells of the helix coils."""
    coils: list[Cell] = []
    for bi, (title, band, _opts) in enumerate(bands):
        cells = band_cells(cats, P, bi)
        if bi in look.no_helix_to:
            for c in band_labels(P, cells):
                if P.labels[c][0].startswith(HELIX_TO):
                    del P.labels[c]
        word = title.split()[0]
        by = look.shift.get(word, 0)
        if by:
            shift_band(P, cells, by)
        link_ends(cats, P, bi, band, look.link_run.get(word, 0), look.link_label.get(word, ""))
        coils += helix_coils(cats, P, bi, band, look.helix_run.get(bi, {}), look.helix_name.get(bi, {}))
    if look.left_columns:
        _move(P, set(P.cells), list(P.labels), look.left_columns)
    return tuple((x + look.left_columns, y) for x, y in coils)


def _strand_cells(P: Any, bi: int, sids: Iterable[str]) -> set[Cell]:
    keys = {("track", f"b{bi}:{sid}") for sid in sids}
    return {cell for cell, tracks in P.cells.items() if keys & set(tracks.values())}


def station_spots(cats: ModuleType, stations: ModuleType, P: Any, bands: Bands) -> tuple[Spot, ...]:
    """A Spot per station of the sheet, over its columns, on the side station_side gives it, desk_station_side laid
    over (`stations`: the plugin's module). CatsPanelError on a station with no switch on the desk."""
    out: dict[str, Spot] = {}
    named: set[str] = set()
    for bi, (_title, band, opts) in enumerate(bands):
        nodes = band["nodes"]
        for name, entry in stations.entries(opts).items():
            named.add(name)
            mine = {n for n, d in nodes.items() if d["kind"] in ("switch", "dx") and d["label"] in entry["switches"]}
            points = [cell for (cell, _), p in P.points.items() if p["node"][0] == bi and p["node"][1] in mine]
            if points:
                out[name] = _spot(
                    P, band_cells(cats, P, bi), points, _own_tracks(stations, P, bi, band, entry), entry, name
                )
    lost = sorted(named - set(out))
    if lost:
        raise CatsPanelError(f"stations.csv: none of the switches of {', '.join(lost)} is on the desk")
    return tuple(out.values())


def _own_tracks(stations: ModuleType, P: Any, bi: int, band: Band, entry: Mapping[str, Any]) -> set[Cell]:
    return _strand_cells(P, bi, stations.listed_strands(band, entry))


def _spot(
    P: Any, cells: Collection[Cell], points: list[Cell], listed: Collection[Cell], entry: Mapping[str, Any], name: str
) -> Spot:
    """The Spot of station `name`: past the band's outermost track, or at "tracks" past its own (its points and
    `listed` tracks), or at "span" past any in its columns."""
    own = [*points, *listed]
    lo, hi = min(x for x, _ in own), max(x for x, _ in own)
    past = {
        "band": cells,
        "tracks": own,
        "span": [(x, y) for x, y in cells if lo <= x <= hi],
    }[entry["at"]]
    rows = [y for _, y in past]
    row, away = (min(rows) - 1, -1) if entry["side"] == "top" else (max(rows) + 1, 1)
    return Spot(name, (lo + hi) / 2, row, away)
