"""build_staging_sets.py [--check]

Write every level's station and control-point membership, in every place the build reads it, from the two files the owner
edits (jmri/layouts/hart/data/schematic/):

  stations.csv   level,station,switches,tracks,desk_code,desk_plate,notes   the stations of every level (one file, a level
                 column); `tracks` blank counts the tracks that run from the switches, `none` counts none, else the
                 block IDs of its tracks, ";" between (block:3B-end), written to station_tracks by the name store's
                 names (hartlib.layout.railroad_facts.station_tracks); `desk_code` names the
                 station's desk area
  sheets.csv     sheet_id,level,sheet,stations,notes              the station detail sheets of every level, each the
                 stations whose station_id is in `stations` (";" between), its switches the sorted union of theirs;
                 sheet_id is sheet: and the name in lower-case words joined by - (sheet:south-yard)

The control points (the limits the drawings bracket and the CATS desk names, plan_generated.json's control_points)
are the desk areas: the stations that share a desk code, named by the first of them, each holding its stations' own
switches. A station whose switches all lie in another's is nested in it and takes them for its own desk area
(none today; West Yard in Brick shares its code BK, so it is part of that area). hartlib.layout.railroad_facts.read_desk_areas is the one reader;
stations that partly overlap, or a switch in two nested stations, stop it. The signal rule's own interlockings are
another fact: interlockings.csv, every level.

BUILT names the sections written and each one's levels. A section with no row of its levels in either file is not
written: main_upper has none so far, so build_device_map.py writes its control points and its two whole-level sheets
stay in preferences.json.

What it writes, and nothing else of those files:

  plan_generated.json          each section: the keys control_points, stations and station_tracks
  preferences_generated.json   each section with a sheet: the key detail_sheets
(through hartlib.layout.layer_files, which keeps the other sections and the notes as they are, and merges each file under
the owner's hand file, plan_overrides.json and preferences.json, for every reader). It writes neither hand file, and
stops when a section it writes holds detail_sheets in preferences.json: a hand value wins the merge and would hide the
generated one.

The older data/control_points.csv and schematic/control_points_staging.csv are gone (level-unification step 8,
2026-11-20): their readers build the same rows from stations.csv and switches.csv
(hartlib.layout.railroad_facts.station_group_rows).

Every switch of a written section's levels (switches.csv) is in one desk area and every station switch is a switch of
its level, written as the drawings label it (both halves of a main or upper crossover: 119A, 119B); a
sheet's stations are stations of its level. A row that breaks a rule stops the
build with the file and line. --check regenerates in memory and exits 1 if a file differs.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import publish_draft as pd  # noqa: E402  DATA
from hartlib.layout import hand_lists, layer_files  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import railroad_facts as rf  # noqa: E402
from hartlib.layout.levels import MAIN_UPPER, STAGING, Level, parse_level  # noqa: E402
from hartlib.layout.railroad_facts import DeskArea, FactsError, station_group_rows  # noqa: E402

STATIONS = pd.DATA / "stations.csv"
SHEETS = hand_lists.SHEETS_FILE  # the station detail sheets (hartlib.layout.hand_lists.read_sheet_rows)
# the sections of plan_generated.json and preferences_generated.json this writes, each with its levels' rows
BUILT: dict[str, tuple[Level, ...]] = {"staging": (STAGING,), "main_upper": MAIN_UPPER}
SWITCHES = paths.LAYOUT_DATA / "switches.csv"
Labels = Mapping[str, tuple[str, ...]]  # {switch number: its labels on the drawings} (switch_labels)


class SetsError(ValueError):
    """A master file breaks a rule; the message names the file and line."""


@dataclass(frozen=True)
class Station:
    line: int
    name: str
    switches: tuple[str, ...]
    tracks: tuple[str, ...] | None  # None: the tracks that run from its switches
    station_id: str = ""  # its station_id (st:barn), which a sheet names it by


SHEET_ID = re.compile(r"sheet:[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Sheet:
    line: int
    name: str
    stations: tuple[str, ...]  # the names of its stations
    sheet_id: str = ""


def _where(path: Path, line: int) -> str:
    return f"{path.name} line {line}"


def _split(cell: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in re.split(r"[;,]", cell) if p.strip())


def switch_labels(path: Path = SWITCHES, level: Level = STAGING) -> Labels:
    """{switch number: its labels on the drawings} of `level` in switches.csv (rf.read_switch_rows, every row checked):
    each half cell of a row keyed by its half (119A, 119B), else the number."""
    out: dict[str, tuple[str, ...]] = {}
    try:
        for r in rf.read_switch_rows(path):
            if r.level == level:
                out[str(r.switch)] = (*out.get(str(r.switch), ()), r.half) if r.half else (str(r.switch),)
    except FactsError as exc:
        raise SetsError(str(exc)) from exc
    return out


def _labelled(switches: tuple[str, ...], labels: Labels) -> tuple[str, ...]:
    return tuple(label for s in switches for label in labels[s])


def read_masters(
    path: Path = STATIONS, switches: Labels | None = None, level: Level = STAGING
) -> tuple[list[DeskArea], list[Station]]:
    """(the desk areas, the stations) of `level` in stations.csv, each in file order (rf.read_desk_areas' rules), their
    switches by the labels in `switches`, the level's switches (switch_labels unless given)."""
    known = switch_labels(level=level) if switches is None else switches
    try:
        every = rf.read_stations(path)
        rows = [st for st in every if st.level == level]
        areas = [
            replace(a, switches=_labelled(a.switches, known))
            for a in rf.desk_areas(every, path, known, level)
            if a.level == level
        ]
        named = rf.station_tracks(rows, path)  # the tracks' names, by their block IDs, from the name store
        ids = {r["station"]: r["station_id"] for _line, r in rf.read_rows(path, ("station",), optional=("station_id",))}
    except FactsError as exc:
        raise SetsError(str(exc)) from exc
    stations = [
        Station(
            st.line,
            st.name,
            _labelled(st.switches, known),
            None if st.track_ids is None else tuple(n.removeprefix("Track ") for n in named.get(st.name, ())),
            ids.get(st.name, ""),
        )
        for st in rows
    ]
    return areas, stations


def _sheet_level(where: str, row: Mapping[str, str]) -> Level:
    try:
        return parse_level(row["level"], f"{where} ({row['sheet']})")
    except FactsError as exc:
        raise SetsError(str(exc)) from exc


def built_sections(stations: Path = STATIONS, sheets: Path = SHEETS) -> list[str]:
    """The sections of BUILT with a row of one of their levels in either file, and staging's."""
    try:
        used = {st.level for st in rf.read_stations(stations)}
        used |= {_sheet_level(_where(sheets, line), r) for line, r in hand_lists.read_sheet_rows(sheets)}
    except FactsError as exc:
        raise SetsError(str(exc)) from exc
    return [section for section, levels in BUILT.items() if STAGING in levels or used & set(levels)]


def read_sheets(
    stations: list[Station], path: Path = SHEETS, stations_path: Path = STATIONS, level: Level = STAGING
) -> list[Sheet]:
    """The detail sheets of `level` in file order, each with its stations' names. Stops on a sheet_id that is not
    sheet:<lower-case words joined by ->, a sheet_id or name given twice, or a sheet naming no station or an item that
    is no station_id of the stations."""
    known = {s.station_id: s.name for s in stations if s.station_id}
    out: list[Sheet] = []
    names: dict[str, int] = {}  # sheet name -> its line
    sheet_ids: dict[str, int] = {}  # sheet_id -> its line
    try:
        rows = hand_lists.read_sheet_rows(path)
    except FactsError as exc:
        raise SetsError(str(exc)) from exc
    for line, r in rows:
        where = _where(path, line)
        mine = _sheet_level(where, r) == level
        if not r["sheet"] or r["sheet"] in names:
            raise SetsError(f"{where}: sheet {r['sheet']!r} is empty or also on line {names.get(r['sheet'])}")
        names[r["sheet"]] = line
        if not SHEET_ID.fullmatch(r["sheet_id"]) or r["sheet_id"] in sheet_ids:
            raise SetsError(
                f"{where} ({r['sheet']}): sheet_id {r['sheet_id']!r} is not sheet:<lower-case words joined "
                f"by -> or is also on line {sheet_ids.get(r['sheet_id'])}"
            )
        sheet_ids[r["sheet_id"]] = line
        if not mine:
            continue
        st = _split(r["stations"])
        if not st:
            raise SetsError(f"{where} ({r['sheet']}): no stations")
        bad = [s for s in st if s not in known]
        if bad:
            raise SetsError(f"{where} ({r['sheet']}): {', '.join(bad)} is no station_id in {stations_path.name}")
        out.append(Sheet(line, r["sheet"], tuple(known[s] for s in st), r["sheet_id"]))
    return out


def sheet_switches(sheet: Sheet, stations: list[Station]) -> list[str]:
    by_name = {s.name: s for s in stations}
    labels = {sw for n in sheet.stations for sw in by_name[n].switches}
    return sorted(labels, key=lambda label: (int(label.rstrip("AB")), label))


def generated_keys(cps, stations) -> dict:
    """The keys of a plan_generated.json section this writes, from the desk areas (stations.csv) alone."""
    over = {}
    over["stations"] = {s.name: list(s.switches) for s in stations}
    over["control_points"] = {c.name: {"switches": list(c.switches), "code": c.code} for c in cps}
    over["station_tracks"] = {s.name: list(s.tracks) for s in stations if s.tracks is not None}
    over["_control_points"] = (
        "Written by jmri/build/schematic/build_staging_sets.py from stations.csv (stations, "
        "station_tracks, and control_points: the desk areas, by desk_code); edit that "
        "file, not these keys."
    )
    return over


SECTION_NOTES = {
    "staging": "South Yard covers the yard and the Barn (owner, 2026-11-14); West Yard pairs the hand map with Brick "
    "and Plane; Princess is the hand map's Shenango. ",
}


def generated_preferences(sheets, stations, section: str) -> dict:
    """The keys of preferences_generated.json's `section` this writes, from sheets.csv and stations.csv."""
    note = (
        "Layer 3: the station sheets `schematic detail` draws, name to switches. May overlap the stations "
        f"(stations.csv). {SECTION_NOTES.get(section, '')}Written by jmri/build/schematic/build_staging_sets.py from "
        "sheets.csv (each sheet the sorted union of its stations' switches); edit that file, not this key."
    )
    return {"detail_sheets": {s.name: sheet_switches(s, stations) for s in sheets}, "_detail_sheets": note}


def check_hand_preferences(data: Path, section: str) -> None:
    """Stop when preferences.json's `section` holds a key this writes: the merge keeps a hand value over a
    generated one (hartlib.layout.layer_files.merge), so a hand copy would hide what sheets.csv says."""
    hand = layer_files.read("preferences", section, data)
    keys = generated_preferences([], [], section)
    clash = [k for k in keys if k in hand and not k.startswith("_")]  # a note hides nothing
    if clash:
        raise SetsError(
            f"preferences.json[{section}] holds {', '.join(clash)}: build_staging_sets.py writes "
            f"{'it' if len(clash) == 1 else 'them'} to preferences_generated.json from sheets.csv; "
            "delete the hand copy"
        )


def wanted(data: Path | None = None) -> dict[Path, str]:
    """{layer file: the whole text it should hold} (data: the layer folder, pd.DATA unless given)."""
    data = pd.DATA if data is None else data
    plan, prefs = {}, {}
    for section in built_sections():
        cps, stations, sheets = [], [], []
        for level in BUILT[section]:
            areas, held = read_masters(level=level)
            cps += areas
            stations += held
            sheets += read_sheets(held, level=level)
        plan[section] = generated_keys(cps, stations)
        if sheets:
            prefs[section] = generated_preferences(sheets, stations, section)
    try:  # stop here, at the source, if a switch has no OS block: the website build and the layout checks read
        # these rows through station_group_rows and would stop later (step 8)
        station_group_rows(STATIONS, SWITCHES)
    except FactsError as exc:
        raise SetsError(str(exc)) from exc
    try:
        for section in prefs:
            check_hand_preferences(data, section)
        return {
            **layer_files.generated_texts(plan, data),
            **layer_files.generated_texts(prefs, data, layer_files.PREFS_GENERATED),
        }
    except layer_files.LayerFileError as exc:
        raise SetsError(str(exc)) from exc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if a file is stale")
    args = ap.parse_args(argv)
    try:
        want = wanted()
    except SetsError as exc:
        print(f"build_staging_sets.py: {exc}", file=sys.stderr)
        return 2
    stale = [p for p, text in want.items() if p.read_text(encoding="utf-8") != text]
    if args.check:
        for p in stale:
            print(f"{p.name} is stale: run python3 jmri/build/schematic/build_staging_sets.py", file=sys.stderr)
        if not stale:
            print(f"{', '.join(BUILT)} stations, control points and sheets are current")
        return 1 if stale else 0
    for p in stale:
        p.write_text(want[p], encoding="utf-8")
        print(f"wrote {p.name}")
    if not stale:
        print(f"{', '.join(BUILT)} stations, control points and sheets are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
