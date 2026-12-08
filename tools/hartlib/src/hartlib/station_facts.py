"""stations.csv read strictly: the stations of every level, their desk areas and the desk areas' switch
labels (hartlib.railroad_facts gives these names too; hartlib.railroad has the layers and the rules)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import track_names
from .errors import FactsError
from .fact_rows import _where, read_rows
from .levels import Level, parse_level
from .switch_rows import HALF_OS_ID, OS_BLOCK, SwitchRow, read_switch_rows

STATION_COLUMNS = ("level", "station", "switches", "tracks", "desk_code")
STATION_OPTIONAL = ("desk_plate", "notes")  # an absent desk_plate column puts no plate on the desks
DESK_CODE = re.compile(r"[A-Z]+")


@dataclass(frozen=True)
class Station:
    """A station of stations.csv (every level; one row each). `tracks` is the cell as written: blank counts the
    tracks from the switches, `none` none, else the block IDs of its tracks, `;` between them (block:3B-end;
    block:3C-end), whose names station_tracks gives from the name store; `desk_code` names its
    desk area; `desk_plate` (yes) puts a control point plate with its name on the CATS desks
    (cats_panel_dress.station_plates)."""

    line: int
    level: Level
    name: str
    switches: tuple[str, ...]
    tracks: str
    desk_code: str
    notes: str = ""
    desk_plate: bool = False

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


def station_tracks(stations: list[Station], path: Path) -> dict[str, tuple[str, ...]]:
    """{station: the names of the tracks its `tracks` cell gives ("Track W-1", in cell order)} of each station of
    `stations` (read_stations of `path`) whose cell lists block IDs, each named by the name store
    (hartlib.track_names.names_by_id: the owner's name in devices_field.csv, else the generated one, beside the
    schematic folder `path` sits in), so a renamed track changes no row of stations.csv. FactsError naming the file
    and line on an ID the store has no block for."""
    out = {}
    for st in stations:
        ids = st.track_ids
        if not ids:
            continue
        try:
            names = track_names.names_by_id(
                ids, Path(path).parent, f"{_where(path, st.line)} ({st.name}) tracks", levels={str(st.level)}
            )
        except track_names.TrackNameError as exc:
            raise FactsError(str(exc)) from exc
        out[st.name] = tuple(names[i] for i in ids)
    return out


@dataclass(frozen=True)
class DeskArea:
    """A desk area: the stations of one level that share a desk code, named by the first of them in
    the file. Its switches are its stations' own: a station's switches less those of the stations nested in it (a
    station whose switches all lie in another's, as Engine House in Barn), in file order. These are the control
    points the drawings bracket and the CATS desks name (plan_generated.json's control_points, build_staging_sets)."""

    line: int  # the naming station's line
    level: int
    name: str
    code: str
    switches: tuple[str, ...]
    stations: tuple[str, ...]
    notes: str = ""  # the naming station's notes


def _station_switches(cell: str, at: str) -> tuple[str, ...]:
    """The switch numbers of a station's `switches` cell (; or , between them). FactsError naming `at` on none, one
    that is not a number and one listed twice."""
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
    """FactsError naming `at` on a desk code that is missing, more than one, or not capital letters."""
    if not code:
        raise FactsError(f"{at}: no desk code (every station is in one desk area)")
    if re.search(r"[\s,;/]", code):
        raise FactsError(f"{at}: two desk codes in {code!r}; a station is in one desk area")
    if not DESK_CODE.fullmatch(code):
        raise FactsError(f"{at}: desk code {code!r} is not capital letters")


def _check_tracks(cell: str, at: str) -> None:
    """FactsError naming `at` on a `tracks` cell that is not blank, none, or block IDs with ; between them, each
    given once."""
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
    is missing, not capital letters, or more than one, and a desk_plate that is not yes or empty."""
    out: list[Station] = []
    names: dict[str, int] = {}  # station -> its line
    for line, r in read_rows(path, STATION_COLUMNS, optional=STATION_OPTIONAL):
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
        if r["desk_plate"] not in ("", "yes"):
            raise FactsError(f"{at}: desk_plate is yes or empty, not {r['desk_plate']!r}")
        _check_tracks(r["tracks"], at)
        out.append(Station(line, level, name, sw, r["tracks"], r["desk_code"], r["notes"], r["desk_plate"] == "yes"))
    return out


def nested_own_areas(stations: list[Station]) -> set[str]:
    """The names of the stations nested in a station of another desk area (Engine House, EH, in Barn, BN): the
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
    """{desk code: its stations, in file order}, the codes in the order they first appear; the first station of a
    code names its area. FactsError on a code used on two levels."""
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
    """FactsError on a desk area whose first station lies inside another station of the same area."""
    for code, held in members.items():
        lead = held[0]
        outer = next((st for st in held if set(lead.switches) < set(st.switches)), None)
        if outer is not None:
            raise FactsError(
                f"{_where(path, lead.line)} ({lead.name}): the first station of desk area {code} lies "
                f"inside {outer.name} (line {outer.line}) of the same area; list {outer.name} first, as "
                "the area takes its name from its first station"
            )


def _check_staging_switches(
    stations: list[Station], areas: list[DeskArea], switches: Iterable[str], path: Path
) -> None:
    """FactsError on a staging station switch that is none of `switches` (staging's switch numbers), and on one of
    `switches` that no staging desk area of `areas` holds."""
    known = set(switches)
    for st in stations:
        for s in st.switches:
            if st.level == 1 and s not in known:
                raise FactsError(
                    f"{_where(path, st.line)} ({st.name}): switch {s} is no staging switch (level 1 of switches.csv)"
                )
    held_all = {s for a in areas if a.level == 1 for s in a.switches}
    lost = sorted(known - held_all, key=lambda s: (len(s), s))
    if lost:
        raise FactsError(f"{path.name}: staging switch(es) {', '.join(lost)} are in no desk area")


def desk_areas(stations: list[Station], path: Path, switches: Iterable[str] | None = None) -> list[DeskArea]:
    """The desk areas of `stations` (read from `path`, named in errors), each named by its first station: first the
    areas nested in no other area's station, then those that are (nested_own_areas: Engine House), each in the order
    its code first appears.
    `switches`, when given, are staging's switch numbers (level 1 of switches.csv): each must be in one staging desk
    area and every staging station switch one of them. Stops on a code used on two levels, an area left with no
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
        _check_staging_switches(stations, out, switches, path)
    return out


def read_desk_areas(path: Path, switches: Iterable[str] | None = None) -> list[DeskArea]:
    """desk_areas of the stations in `path` (stations.csv)."""
    return desk_areas(read_stations(path), path, switches)


STATION_GROUP_COLUMNS = ("cp_key", "cp_name", "level", "switches", "notes", "code")


def half_text(number: int | str, name: str, letter: str) -> str:
    """The lower-case label of a crossover half with `letter` (a or b, by its ID): its number and letter ("23a"), or
    the bare number while the owner's name is "OS Switch <n>" and the half is a (staging's OS Switch 7, which has
    always been labelled 7). The letter is never read off the name: a half named like the other one still gets its
    own."""
    return str(number) if letter == "a" and name == f"OS Switch {number}" else f"{number}{letter}"


HalfLetters = Mapping[tuple[str, str], str]  # {(level, OS block id): letter}: hand_lists.half_letters


def os_label(r: SwitchRow, where: Path, letters: HalfLetters | Callable[[], HalfLetters] | None = None) -> str:
    """The label a desk area gives a switch row's OS block: "19", or a crossover half's "7", "7b", "23a". A switch's
    one OS block (os_id os:<n>) is its name less "OS Switch " while the name keeps that form for its number, else the
    number; a crossover half (os_id os:<n>:A-<end>) is half_text of its letter by its ID from `letters` ({(level, id):
    letter}, hartlib.hand_lists.half_letters, or a callable that gives them, read when a half is met). FactsError on a
    half with no letter there."""
    if not HALF_OS_ID.fullmatch(r.os_id):
        m = OS_BLOCK.fullmatch(r.os_block)
        if m and int(m.group(1)) == r.switch:
            return r.os_block.removeprefix("OS Switch ")
        if r.os_id == f"os:{r.switch}":
            return str(r.switch)
        raise FactsError(
            f"{_where(where, r.line)} (Switch {r.switch}): {r.os_id or 'no os_id'} is named "
            f"{r.os_block!r}, which gives no label"
        )
    letter = (letters() if callable(letters) else letters or {}).get((str(r.level), r.os_id))
    if letter is None:
        raise FactsError(
            f"{_where(where, r.line)} (Switch {r.switch}): {r.os_id} ({r.os_block}) is a crossover half "
            "with no crossover_half row of block_overrides.csv to give its letter"
        )
    return half_text(r.switch, r.os_block, letter)


def _os_labels(stations: Path, switches: Path) -> dict[str, list[str]]:
    """{switch number: the labels of its OS blocks (os_label), in the order of `switches` (switches.csv)}, a
    crossover half's letter from block_overrides.csv beside `stations`, read when the first half is met."""
    from . import hand_lists  # it imports this module

    letters: dict[tuple[str, str], str] = {}
    loaded = False

    def half_letters() -> dict[tuple[str, str], str]:
        nonlocal loaded
        if not loaded:  # the crossover halves' letters, by ID (os_label), from beside stations.csv
            try:
                letters.update(hand_lists.half_letters(Path(stations).parent / hand_lists.OVERRIDES_NAME))
            except hand_lists.HandListError as exc:
                raise FactsError(str(exc)) from exc
            loaded = True
        return letters

    halves: dict[str, list[str]] = {}
    for r in read_switch_rows(switches):
        if r.os_block:
            halves.setdefault(str(r.switch), []).append(os_label(r, switches, half_letters))
    return halves


def station_group_rows(stations: Path, switches: Path) -> list[dict[str, str]]:
    """The desk areas of every level (staging's only so far: the drawings' brackets and the CATS desk names; each
    row carries its level, so a caller that wants one level filters on it) in the shape the older
    data/control_points.csv had: cp_key the name in lower case with
    underscores (a key, not a place id: cp_id is interlockings.csv's cp:<name>, hartlib.places), level, code and
    notes the area's, and switches the OS block of each switch (a crossover by its halves, 7 as 7,7b and 23 as 23a,23b, from the os_block of its switches.csv rows, os_label: a renamed half by
    its number and its letter in block_overrides.csv beside `stations`), "," between. Stops with
    FactsError, naming the file, line and station, on what read_desk_areas or read_switch_rows stops on or a switch
    with no OS block."""
    halves = _os_labels(stations, switches)
    rows = read_stations(stations)
    inner = _innermost(rows, stations)
    out = []
    for a in desk_areas(rows, stations):
        sw = []
        for s in a.switches:
            if s not in halves:
                st = inner[(a.level, s)]  # the station that holds it for its area, not the one it lies in
                raise FactsError(
                    f"{_where(stations, st.line)} ({st.name}): switch {s} has no OS block in {switches.name}"
                )
            sw += sorted(halves[s])
        out.append(
            dict(
                cp_key=re.sub(r"\W+", "_", a.name.lower()),
                cp_name=a.name,
                level=str(a.level),
                switches=",".join(sw),
                notes=a.notes,
                code=a.code,
            )
        )
    return out
