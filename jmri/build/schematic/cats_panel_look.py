"""build_cats_panel.py's look step on the plugin's finished panel (cats.panel, before it is written): a band stood
right of the margin, the "HELIX TO" labels left off a level, and where the station names and helix coils go. The
station names, their switches and the side each stands on are the sheet's own (the plugin's stations.entries)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, NamedTuple

from hartlib.layout import layer_files

from cats_panel_bound import Band, Bands
from cats_panel_facts import CatsPanelError

Cell = tuple[int, int]  # a desk cell: (column, row)

HELIX_TO, LINK_TO = "HELIX TO ", ": TO "  # how the plugin words an end label (cats.panel's end_labels)


class Look(NamedTuple):
    """preferences.json's desk look: cells right by band (its title's first word), and the bands with no HELIX TO."""

    shift: Mapping[str, int]
    no_helix_to: frozenset[int]


class Spot(NamedTuple):
    """Where a station's name goes: centred on column `centre` in `row`, else a row further out (`away`, -1 or 1)."""

    name: str
    centre: float
    row: int
    away: int


class Marks(NamedTuple):
    stations: tuple[Spot, ...] = ()
    coils: tuple[Cell, ...] = ()


NO_LOOK = Look({}, frozenset())


def read_look(data: Path, bands: Bands, bound_bi: int) -> Look:
    """The look `data`'s preferences.json asks for; CatsPanelError on a shift for a band that is not drawn."""
    whole = layer_files.read_file("preferences", data)
    page = whole["main_upper"]
    shift = page.get(layer_files.DESK_BAND_SHIFT, {})
    unknown = sorted(set(shift) - {title.split()[0] for title, _, _ in bands})
    if unknown:
        raise CatsPanelError(f"preferences.json: {layer_files.DESK_BAND_SHIFT} names no band {', '.join(unknown)}")
    off = {name for name in ("staging", "main_upper") if whole[name].get(layer_files.DESK_HELIX_TO_LABELS) is False}
    return Look(
        shift, frozenset(bi for bi in range(len(bands)) if ("staging" if bi == bound_bi else "main_upper") in off)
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
    """Move a band's `cells` and its labels, but not its title, `by` columns right on panel `P`."""
    mine = set(cells)
    cell = lambda c: (c[0] + by, c[1]) if c in mine else c
    edge = lambda k: (cell(k[0]), k[1])
    moving = {c: (c[0] + by, c[1]) for c in band_labels(P, mine)}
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


def link_label_beside(cats: ModuleType, P: Any, cells: Collection[Cell]) -> None:
    """Put a shifted band's connector label beside its west end, as the sheet has it, when that spot is clear."""
    for (x, y), edge in P.shared:
        if (x, y) not in cells or edge != "LEFT":
            continue
        for at in [c for c in band_labels(P, cells) if LINK_TO in P.labels[c][0]]:
            text, _, font = P.labels[at]
            if clear(cats, P, (x - 1, y), "RIGHTCENT", text, font):
                P.labels[(x - 1, y)] = (text, "RIGHTCENT", font)
                del P.labels[at]


def helix_coils(cats: ModuleType, P: Any, bi: int, band: Band) -> list[Cell]:
    """The free cell past each helix track's end on band `bi`, an end label there moved one cell on.
    CatsPanelError when track fills the cell."""
    helix = {n for n, d in band["nodes"].items() if d.get("sub") == "helix"}
    ends = {("track", f"b{bi}:{sid}") for sid, s in band["strands"].items() if {s["src"][0], s["dst"][0]} & helix}
    out = []
    for cell, edge in sorted(P.shared):
        if not ends & set(P.cells[cell].values()):
            continue
        past, _ = cats.neighbour(cell, edge)
        if past in P.cells:
            raise CatsPanelError(f"the helix end at {cell} has track in the next cell {past}: no room for its coil")
        if past in P.labels:
            P.labels[(2 * past[0] - cell[0], past[1])] = P.labels.pop(past)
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
        by = look.shift.get(title.split()[0], 0)
        if by:
            shift_band(P, cells, by)
            link_label_beside(cats, P, band_cells(cats, P, bi))
        coils += helix_coils(cats, P, bi, band)
    return tuple(coils)


def _strand_cells(P: Any, bi: int, sids: Iterable[str]) -> set[Cell]:
    keys = {("track", f"b{bi}:{sid}") for sid in sids}
    return {cell for cell, tracks in P.cells.items() if keys & set(tracks.values())}


def station_spots(cats: ModuleType, stations: ModuleType, P: Any, bands: Bands) -> tuple[Spot, ...]:
    """A Spot per station of the sheet, over the columns and on the side of the track its bar has there (`stations`:
    the plugin's module). CatsPanelError on a station with no switch on the desk."""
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
