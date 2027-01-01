"""stations.csv and interlockings.csv read strictly: the stations, their desk areas and the interlockings. It sits
below hartlib.layout.places; station_facts and railroad_facts give its names too."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import permanent_numbers, track_names
from ..core.errors import FactsError
from .fact_rows import _where, read_rows
from .levels import ALL_LEVELS, LOWER, NAMES, Level, parse_level

STATION_COLUMNS = ("level", "station", "switches", "tracks", "desk_code")
STATION_OPTIONAL = ("notes",)
DESK_CODE = re.compile(r"[A-Z]+")


@dataclass(frozen=True)
class Station:
    """A station of stations.csv (every level; one row each). `tracks` is the cell as written: blank counts the
    tracks from the switches, `none` none, else the block IDs of its tracks, `;` between them (block:3B-end;
    block:3C-end), whose names station_tracks gives from the name store; `desk_code` names its
    desk area."""

    line: int
    level: Level
    name: str
    switches: tuple[str, ...]
    tracks: str
    desk_code: str
    notes: str = ""

    @property
    def track_ids(self) -> tuple[str, ...] | None:
        """The block IDs of its `tracks` cell: None when blank (its tracks are counted from its switches), () for
        `none`."""
        if not self.tracks:
            return None
        if self.tracks == STATION_NO_TRACKS:
            return ()
        return tuple(t.strip() for t in self.tracks.split(";"))  # read_stations refuses an empty entry


STATION_NO_TRACKS = "none"  # the `tracks` cell of a station that counts no track


@dataclass(frozen=True)
class DeskArea:
    """A desk area: the stations of one level that share a desk code, named by the first of them in
    the file. Its switches are its stations' own: a station's switches less those of the stations nested in it (a
    station whose switches all lie in another's), in file order. These are the control
    points the drawings bracket and the CATS desks name (plan_generated.json's control_points, build_station_sets)."""

    line: int  # the naming station's line
    level: int
    name: str
    code: str
    switches: tuple[str, ...]
    stations: tuple[str, ...]
    notes: str = ""  # the naming station's notes


def _station_switches(cell: str, at: str) -> tuple[str, ...]:
    sw = tuple(s.strip() for s in re.split(r"[;,]", cell) if s.strip())
    if not sw:
        raise FactsError(f"{at}: no switches")
    for s in sw:
        if not s.isdigit():
            raise FactsError(f"{at}: switches is a list of switch numbers, not {cell!r}")
        if sw.count(s) > 1:
            raise FactsError(f"{at}: lists switch {s} twice")
    return sw


def _check_desk_code(code: str, at: str) -> None:
    if not code:
        raise FactsError(f"{at}: no desk code (every station is in one desk area)")
    if re.search(r"[\s,;/]", code):
        raise FactsError(f"{at}: two desk codes in {code!r}; a station is in one desk area")
    if not DESK_CODE.fullmatch(code):
        raise FactsError(f"{at}: desk code {code!r} is not capital letters")


def _check_tracks(cell: str, at: str) -> None:
    if not cell or cell == STATION_NO_TRACKS:
        return
    ids = [t.strip() for t in cell.split(";")]
    if "" in ids:
        raise FactsError(f"{at}: tracks {cell!r} has an empty entry (a ; with no block ID beside it)")
    bad = [t for t in ids if not t.startswith(track_names.BLOCK_PREFIX)]
    if bad:
        raise FactsError(
            f"{at}: tracks is blank, none, or the block IDs of its tracks with ; between them "
            f"(block:3B-end; the names are the name store's), not {', '.join(map(repr, bad))}"
        )
    if len(set(ids)) != len(ids):
        raise FactsError(f"{at}: tracks lists a block twice ({cell!r})")


def read_stations(path: Path) -> list[Station]:
    """The stations in file order. Stops, naming the file, line and station, on a level that is not 1, 2 or 3, a name
    that is empty or given twice, no switches, a switch that is not a number or is listed twice, and a desk code that
    is missing, not capital letters, or more than one."""
    out: list[Station] = []
    names: dict[str, int] = {}  # station -> its line
    for line, r in permanent_numbers.filled_rows(path, read_rows(path, STATION_COLUMNS, optional=STATION_OPTIONAL)):
        where = _where(path, line)
        name = r["station"]
        if not name:
            raise FactsError(f"{where}: the station has no name")
        at = f"{where} ({name})"
        if name in names:
            raise FactsError(f"{where}: station {name!r} is also on line {names[name]}")
        names[name] = line
        level = parse_level(r["level"], at)
        sw = _station_switches(r["switches"], at)
        _check_desk_code(r["desk_code"], at)
        _check_tracks(r["tracks"], at)
        out.append(Station(line, level, name, sw, r["tracks"], r["desk_code"], r["notes"]))
    return out


def nested_own_areas(stations: list[Station]) -> set[str]:
    """The names of the stations nested in a station of another desk area (none today): the
    stations that make a desk area of their own inside another station. A station nested in one of its own desk area
    (West Yard in Brick, both BK) is not one: it is part of that area. The Layout Editor build may leave these out of
    its station names (preferences.json le_nested_station_labels)."""
    out = set()
    for a in stations:
        sa = set(a.switches)
        if any(b.level == a.level and b.desk_code != a.desk_code and sa < set(b.switches) for b in stations):
            out.add(a.name)
    return out


def _innermost(stations: list[Station], path: Path) -> dict[tuple[int, str], Station]:
    """{(level, switch): the innermost station holding it}. Two stations of a level that share a switch must nest
    (one's switches all inside the other's), so the stations holding a switch run from the largest in to the smallest;
    of them, one at most may be a desk area nested in another area's station (nested_own_areas)."""
    for i, a in enumerate(stations):
        for b in stations[i + 1 :]:
            shared = set(a.switches) & set(b.switches)
            if a.level != b.level or not shared:
                continue
            pair = f"{path.name} lines {a.line} and {b.line}: {a.name} and {b.name}"
            if set(a.switches) == set(b.switches):
                raise FactsError(f"{pair} have the same switches; one station must hold switches the other does not")
            if not (shared == set(a.switches) or shared == set(b.switches)):
                first = sorted(shared, key=int)[0]
                raise FactsError(
                    f"{pair} share switch {first} but neither is inside the other; stations overlap "
                    "only when one is nested in the other"
                )
    own = nested_own_areas(stations)
    holders: dict[tuple[int, str], list[Station]] = {}
    for st in stations:
        for s in st.switches:
            holders.setdefault((st.level, s), []).append(st)
    out = {}
    for (level, s), held in holders.items():
        areas = [st for st in held if st.name in own]
        if len(areas) > 1:
            x, y = areas[:2]
            raise FactsError(
                f"{path.name} lines {x.line} and {y.line}: {x.name} and {y.name} are both desk areas "
                f"nested in another area's station, with switch {s}; a switch is in one such area only"
            )
        out[(level, s)] = min(held, key=lambda st: len(st.switches))
    return out


def _by_desk_code(stations: list[Station], path: Path) -> dict[str, list[Station]]:
    """{desk code: its stations, in file order}; the first names the area. FactsError on a code used on two levels."""
    members: dict[str, list[Station]] = {}
    for st in stations:
        held = members.setdefault(st.desk_code, [])
        lead = held[0] if held else st
        if lead.level != st.level:
            raise FactsError(
                f"{_where(path, st.line)} ({st.name}): desk code {st.desk_code} is level {lead.level}'s "
                f"({lead.name}, line {lead.line}); a desk area is on one level"
            )
        held.append(st)
    return members


def _check_leads(members: Mapping[str, list[Station]], path: Path) -> None:
    for code, held in members.items():
        lead = held[0]
        outer = next((st for st in held if set(lead.switches) < set(st.switches)), None)
        if outer is not None:
            raise FactsError(
                f"{_where(path, lead.line)} ({lead.name}): the first station of desk area {code} lies "
                f"inside {outer.name} (line {outer.line}) of the same area; list {outer.name} first, as "
                "the area takes its name from its first station"
            )


def _check_level_switches(
    stations: list[Station], areas: list[DeskArea], switches: Iterable[str], path: Path, level: Level
) -> None:
    known = set(switches)
    for st in stations:
        for s in st.switches:
            if st.level == level and s not in known:
                raise FactsError(
                    f"{_where(path, st.line)} ({st.name}): switch {s} is no {NAMES[level]} switch "
                    f"(level {level} of switches.csv)"
                )
    held_all = {s for a in areas if a.level == level for s in a.switches}
    lost = sorted(known - held_all, key=lambda s: (len(s), s))
    if lost:
        raise FactsError(f"{path.name}: {NAMES[level]} switch(es) {', '.join(lost)} are in no desk area")


def desk_areas(
    stations: list[Station], path: Path, switches: Iterable[str] | None = None, level: Level = LOWER
) -> list[DeskArea]:
    """The desk areas of `stations` (read from `path`, named in errors), each named by its first station: first the
    areas nested in no other area's station, then those that are (nested_own_areas), each in the order
    its code first appears.
    `switches`, when given, are the switch numbers of `level` in switches.csv: each must be in one desk area of that
    level and every switch of its stations one of them. Stops on a code used on two levels, an area left with no
    switches of its own, an area whose first station lies inside another station of the same area (it would name
    the area), and what _innermost stops on."""
    inner = _innermost(stations, path)
    own = nested_own_areas(stations)
    members = _by_desk_code(stations, path)
    _check_leads(members, path)
    out = []
    for code, held_by in sorted(members.items(), key=lambda kv: kv[1][0].name in own):
        lead = held_by[0]
        held = tuple(s for st in held_by for s in st.switches if inner[(st.level, s)] is st)
        if not held:
            raise FactsError(
                f"desk area {code} ({lead.name}, {_where(path, lead.line)}) has no switches of its own: "
                "the stations nested in its stations hold them all"
            )
        out.append(DeskArea(lead.line, lead.level, lead.name, code, held, tuple(st.name for st in held_by), lead.notes))
    if switches is not None:
        _check_level_switches(stations, out, switches, path, level)
    return out


def read_desk_areas(path: Path, switches: Iterable[str] | None = None, level: Level = LOWER) -> list[DeskArea]:
    """desk_areas of the stations in `path` (stations.csv)."""
    return desk_areas(read_stations(path), path, switches, level)


def control_point_name(switches: Iterable[str]) -> str:
    """The name of a main or upper control point: CP and its lowest switch number."""
    return f"CP {min(switches, key=int)}"


@dataclass(frozen=True)
class Interlocking:
    """An interlocking, the signal rule's control point (interlockings.csv): a group of switches
    whose home signals govern the routes between them. The lower level's are named by place (Brick, Barn); main and
    upper's are "CP <lowest switch>", which are also their control points on the drawings and desks. `area` is the LCOS
    node area of a main or upper interlocking; the lower level leaves it blank, since its areas and desk groups are the
    desk areas of stations.csv (read_desk_areas). `no_train`: the tracks inside it, each by the pair of its switches,
    that the owner says hold no train however long, so the mast rule puts no home mast at their ends
    (no_train_pairs)."""

    line: int
    level: Level
    name: str
    switches: tuple[str, ...]
    area: str
    notes: str = ""
    no_train: tuple[frozenset[str], ...] = ()


def read_interlockings(path: Path, levels: Iterable[int] = ALL_LEVELS) -> list[Interlocking]:
    """The interlockings of `levels` in file order (the whole file is checked whatever `levels` asks for). Stops on a
    level that is not 1, 2 or 3, an interlocking with no switches, a name given twice on one level, a switch in two
    interlockings of one level, a main or upper interlocking with no area or a lower level one with an area."""
    out: list[Interlocking] = []
    seen: dict[tuple[int, str], str] = {}  # (level, switch) -> its interlocking
    names: set[tuple[int, str]] = set()
    rows = read_rows(path, ("level", "interlocking", "switches", "area"), optional=("notes", "no_train"))
    for line, r in permanent_numbers.filled_rows(path, rows):
        where = _where(path, line)
        level = parse_level(r["level"], where)
        name = r["interlocking"]
        sw = tuple(s.strip() for s in r["switches"].split(",") if s.strip())
        if not sw or not all(s.isdigit() for s in sw):
            raise FactsError(f"{where} ({name}): switches is a list of switch numbers, not {r['switches']!r}")
        if level != LOWER:
            name = name or control_point_name(sw)
        if not name or (level, name) in names:
            raise FactsError(f"{where}: an interlocking is named, once per level; {name!r} is not")
        names.add((level, name))
        for s in sw:
            if (level, s) in seen:
                raise FactsError(f"{where}: switch {s} is in {seen[(level, s)]} and {name}")
            seen[(level, s)] = name
        if level == LOWER and r["area"]:
            raise FactsError(
                f"{where} ({name}): a lower level interlocking has no area (stations.csv's desk codes give the lower "
                "level's)"
            )
        if level != LOWER and not r["area"]:
            raise FactsError(f"{where} ({name}): no area (the LCOS node area of a main or upper interlocking)")
        pairs = _no_train(r["no_train"], sw, f"{where} ({name})")
        if pairs and level != LOWER:
            raise FactsError(
                f"{where} ({name}): no_train is for the lower level; the main and upper mast plan does not read it"
            )
        if level in levels:
            out.append(Interlocking(line, level, name, sw, r["area"], r["notes"], pairs))
    return out


def _no_train(cell: str, switches: tuple[str, ...], where: str) -> tuple[frozenset[str], ...]:
    """The no_train cell's switch pairs ("1-5;7-9"), each two different switches of the interlocking. FactsError
    naming `where` otherwise."""
    out: list[frozenset[str]] = []
    for part in (x.strip() for x in cell.split(";") if x.strip()):
        ends = tuple(x.strip() for x in part.split("-"))
        if len(ends) != 2 or ends[0] == ends[1] or not set(ends) <= set(switches):
            raise FactsError(
                f"{where}: no_train is pairs of two of its switches joined by - ({'-'.join(switches[:2])}),"
                f" separated by ;, not {part!r}"
            )
        out.append(frozenset(ends))
    return tuple(out)


def no_train_pairs(interlockings: Iterable[Interlocking]) -> frozenset[frozenset[str]]:
    """Every track of `interlockings` the owner says holds no train, by its pair of switch numbers."""
    return frozenset(p for i in interlockings for p in i.no_train)
