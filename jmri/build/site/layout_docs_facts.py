"""What behind/layout-docs.html states about the layout: the lower level's tracks, switches, stations and detected
sections; www/scripts/build_layout_docs.py fills the page from them.

Lengths and detectors come from block_lengths.csv by level and ID, names and DCC addresses from the device master
(where the owner's name wins), stations from stations.csv and the scale from plan_overrides.json."""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import sys
from pathlib import Path
from typing import TypedDict

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import block_lengths, devices, layer_files, permanent_numbers, railroad  # noqa: E402
from hartlib.layout.railroad_facts import DeviceRow, FactsError  # noqa: E402

LEVEL = railroad.LOWER_LEVEL
SWITCH_NAME = re.compile(r"Switch (\d+)")  # a turnout's name, whose number the page's plans print
Master = dict[tuple[str, str], DeviceRow]  # master_rows: {(level cell, id): row}


class PageError(Exception):
    pass


class Switch(TypedDict):
    """A lower level turnout."""

    name: str
    number: str  # the number in its name; "" when it is not named Switch <n>
    dcc: str
    station: str  # station_at; "" when stations.csv gives it no one station


class Section(TypedDict):
    """A row of the page's list of detected sections (detected_sections)."""

    number: str  # the block's permanent number: a renamed or renumbered section keeps it
    id: str
    name: str
    node: int
    ch: int
    estimate: bool  # no timed length: `inches` is the plan lengths added up
    inches: float


@dataclass
class _Detector:
    """One detector ("Block n-c") as block_lengths.csv's rows on it are read: its section, its parts and lengths."""

    node: int
    ch: int
    id: str | None = None
    name: str | None = None
    plan: float = 0.0
    measured: float | None = None
    parts: list[tuple[str, str]] = field(default_factory=list)  # (part's name, the section it is part of)


def _detectors(
    lengths: dict[str, block_lengths.Block], master: Master, measured: dict[str, block_lengths.Measured]
) -> dict[str, _Detector]:
    """{occupancy sensor: _Detector} of the plan's blocks on a "Block n-c" detector, in file order."""
    by_sensor: dict[str, _Detector] = {}
    for b in lengths.values():
        m = re.fullmatch(r"Block (\d+)-(\d+)", b.occupancy_sensor)
        if not m:
            continue
        row = master.get((b.level, b.id))
        if row is None:
            raise PageError(
                f"block_lengths.csv line {b.line}: {b.id} is no level {b.level} device of the device master"
            )
        d = by_sensor.setdefault(b.occupancy_sensor, _Detector(int(m.group(1)), int(m.group(2))))
        d.plan += b.plan_in
        if row.role == "part":
            d.parts.append((row.user_name, row.part_of))
            continue
        if d.id:
            raise PageError(f"{b.occupancy_sensor} has two sections, {d.name} and {row.user_name}")
        d.id, d.name = b.id, row.user_name
        if row.user_name in measured:
            d.measured = measured[row.user_name].measured_in
    return by_sensor


def detected_sections(
    lengths: dict[str, block_lengths.Block] | None = None,
    master: Master | None = None,
    measured: dict[str, block_lengths.Measured] | None = None,
) -> list[Section]:
    """One row per detector ("Block n-c"), by node and channel. Lengths and detectors come from block_lengths.csv
    (by level and ID), names from the device master, so a rename in the field file reaches the page with no build
    step between. A part (role part: a short piece on its OS block's detector) is folded into its block's row. The
    length is the measured one when the detector was timed (it covers the whole detector), else the plan lengths
    added up, marked as an estimate."""
    # the plan lengths in file order, and the measured rows the page prints for a timed detector (hartlib.layout.block_lengths)
    lengths = block_lengths.plan_blocks() if lengths is None else lengths
    measured = block_lengths.measured_lengths() if measured is None else measured
    master = master_rows() if master is None else master
    numbers = {n.id: number for number, n in permanent_numbers.read().items()}
    out: list[Section] = []
    for sensor, d in _detectors(lengths, master, measured).items():
        if d.id is None or d.name is None:
            raise PageError(f"{sensor} has only parts, no section of its own")
        for piece, owner in d.parts:
            if owner != d.name:
                raise PageError(f"{piece} is a part of {owner} but is on {sensor}, {d.name}'s detector")
        out.append(
            {
                "number": numbers.get(d.id, ""),
                "id": d.id,
                "name": bare(d.name),
                "node": d.node,
                "ch": d.ch,
                "estimate": d.measured is None,
                "inches": d.plan if d.measured is None else d.measured,
            }
        )
    return sorted(out, key=lambda s: (s["node"], s["ch"]))


class Values(TypedDict):
    names: dict[str, str]  # {ID: the name the page shows} of every lower level device
    switches: dict[str, Switch]  # by ID
    stations: list[str]  # the lower level's
    sections: list[Section]
    scale_ratio: float


def bare(name: str) -> str:
    """A track's name as the page shows it: "S-1" for "Track S-1"; an OS block's in full."""
    return name.removeprefix("Track ")


def station_at(stations: list, did: str) -> str:
    """The name of the lower level station of stations.csv holding the switch of turnout ID `did` (switch:<n>); of two,
    the one with fewer switches (West Yard, not Brick, at Switch 3; Engine House, not Barn, at Switch 9). "" when none
    holds it, or two of the same size do."""
    n = did.removeprefix("switch:")
    held = sorted((len(s.switches), s.name) for s in stations if str(s.level) == LEVEL and n in s.switches)
    return "" if not held or (len(held) > 1 and held[0][0] == held[1][0]) else held[0][1]


def master_rows(files: devices.Files | Path | None = None) -> Master:
    """{(level, id): merged device-master row} (hartlib.layout.devices.load: the owner's name wins). `files` a test's copy."""
    return {(r.level_cell, r.id): r for r in devices.load(files) if isinstance(r, DeviceRow) and r.id}


def _switch(row: DeviceRow, stations: list) -> Switch:
    named = SWITCH_NAME.fullmatch(row.user_name)
    return {
        "name": row.user_name,
        "number": named.group(1) if named else "",
        "dcc": row.dcc,
        "station": station_at(stations, row.id),
    }


def _scale_ratio() -> float:
    try:
        return float(layer_files.merged_section("lower")["scale_ratio"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PageError(f"plan_overrides.json has no lower level scale_ratio ({exc!r})") from exc


def gather(files: devices.Files | Path | None = None, stations: Path | None = None) -> Values:
    """The page's values. `files` is the device master's (hartlib.layout.devices.Files of a test's copy), `stations` a
    copy of stations.csv; None the repo's."""
    try:
        master = master_rows(files)
        places = railroad.read_stations(railroad.Sources.under().stations if stations is None else stations)
        lower = {did: row for (level, did), row in master.items() if level == LEVEL}
        return {
            "names": {did: bare(row.user_name) for did, row in lower.items()},
            "switches": {
                did: _switch(row, places)
                for did, row in lower.items()
                if row.layer == "turnout" and row.role == "turnout"
            },
            "stations": [s.name for s in places if str(s.level) == LEVEL],
            "sections": detected_sections(master=master),
            "scale_ratio": _scale_ratio(),
        }
    except FactsError as exc:
        raise PageError(str(exc)) from exc
