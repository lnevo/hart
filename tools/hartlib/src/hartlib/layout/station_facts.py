"""The stations' track names and their desk areas' switch labels (wiki/pipelines/schematic-panels.md); stations.csv's
own reader is hartlib.layout.place_rows, whose names are this module's too."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import Path

from . import hand_lists, track_names
from ..core.errors import FactsError
from .fact_rows import _where
from .place_rows import (
    DESK_CODE as DESK_CODE,
    STATION_COLUMNS as STATION_COLUMNS,
    STATION_NO_TRACKS as STATION_NO_TRACKS,
    STATION_OPTIONAL as STATION_OPTIONAL,
    DeskArea as DeskArea,
    Station as Station,
    _innermost,
    desk_areas as desk_areas,
    nested_own_areas as nested_own_areas,
    read_desk_areas as read_desk_areas,
    read_stations as read_stations,
)
from .switch_rows import HALF_OS_ID, OS_BLOCK, SwitchRow, read_switch_rows


def station_tracks(stations: list[Station], path: Path) -> dict[str, tuple[str, ...]]:
    """{station: the names of the tracks its `tracks` cell gives ("Track W-1", in cell order)} of each station of
    `stations` (read_stations of `path`) whose cell lists block IDs, each named by the name store
    (hartlib.layout.track_names.names_by_id: the owner's name in devices_field.csv, else the generated one, beside the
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


STATION_GROUP_COLUMNS = ("cp_key", "cp_name", "level", "switches", "notes", "code")


def half_text(number: int | str, name: str, letter: str) -> str:
    """The lower-case label of a crossover half with `letter` (a or b, by its ID): its number and letter ("23a"), or
    the bare number while the owner's name is "OS Switch <n>" and the half is a (the lower level's OS Switch 7,
    which has always been labelled 7). The letter is never read off the name: a half named like the other one still gets
    its own."""
    return str(number) if letter == "a" and name == f"OS Switch {number}" else f"{number}{letter}"


HalfLetters = Mapping[tuple[str, str], str]  # {(level, OS block id): letter}: hand_lists.half_letters


def os_label(r: SwitchRow, where: Path, letters: HalfLetters | Callable[[], HalfLetters] | None = None) -> str:
    """The label a desk area gives a switch row's OS block: "19", or a crossover half's "7", "7b", "23a". A switch's
    one OS block (os_id os:<n>) is its name less "OS Switch " while the name keeps that form for its number, else the
    number; a crossover half (os_id os:<n>:A-<end>) is half_text of its letter by its ID from `letters` ({(level, id):
    letter}, hartlib.layout.hand_lists.half_letters, or a callable that gives them, read when a half is met). FactsError on a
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
        if r.os_block or r.half:
            label = os_label(r, switches, half_letters) if r.os_block else r.half
            halves.setdefault(str(r.switch), []).append(label)
    return halves


def station_group_rows(stations: Path, switches: Path) -> list[dict[str, str]]:
    """The desk areas of every level (the lower level's only so far: the drawings' brackets and the CATS desk names;
    each row carries its level, so a caller that wants one level filters on it) in the shape the older
    data/control_points.csv had: cp_key the name in lower case with
    underscores (a key, not a place id: cp_id is interlockings.csv's cp:<name>, hartlib.layout.places), level, code and
    notes the area's, and switches the OS block of each switch (a crossover by its halves, 7 as 7,7b and 23 as 23a,23b, from the os_block of its switches.csv rows, os_label: a renamed half by
    its number and its letter in block_overrides.csv beside `stations`; a main or upper row by its half cell: 105,
    119A), "," between. Stops with FactsError, naming the file, line and station, on what read_desk_areas or
    read_switch_rows stops on or a switch with no row."""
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
