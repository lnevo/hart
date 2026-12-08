"""make drift, industries: industries.csv against the Operations Pro locations (docs/data/drift.md)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from drift_kinds.core import Found, Kind, Side, compare, copy_path

from hartlib import operations

INDUSTRY_MASTER = operations.INDUSTRIES
STS_LOCATIONS = operations.STS_LOCATIONS
OPS_LOCATIONS = operations.OPERATIONS_DIR / "OperationsLocationRoster.xml"
INDUSTRY_FIELDS = {"public_name": "name"}
BLOCK = re.compile(r"\s*([A-Za-z]+) block\b")
STATE = re.compile(r"-[A-Za-z]{2}$")
# why: no master holds the Operations Pro location name; public_name is the working value (owner question, lane H2)
INDUSTRY_NOTE = (
    "a location is an industry's when its name is the industry's name or public_name, else when its comment's block "
    "colour is the colour of the industry's STS locations (sts_locations.csv); the name is compared with public_name; "
    "a location with a spur and no industry is listed as not in the master"
)
STAGING_NOTE = "; left out as staging (their STS town holds only Staging locations): "


def town(name: str) -> str:
    """An STS station or Operations Pro location name as a town: case ignored, a state suffix (-PA) dropped."""
    return STATE.sub("", name.strip()).strip().lower()


def staging_towns(sts_locations: Path) -> set[str]:
    """The STS towns whose locations are all Staging: the offline parties' staging (McKees Rocks-PA, Mckeesport-PA)."""
    tracks: dict[str, set[str]] = {}
    for loc in operations.read_sts_locations(sts_locations).values():
        tracks.setdefault(town(loc.station_name), set()).add(loc.track)
    return {name for name, kinds in tracks.items() if kinds == {"Staging"}}


def industry_colours(industries: list[operations.IndustrySheet], sts_locations: Path) -> dict[str, str]:
    colours: dict[str, set[str]] = {}
    for loc in operations.read_sts_locations(sts_locations).values():
        if loc.color and loc.track != "Staging":
            colours.setdefault(loc.remarks, set()).add(loc.color.lower())
    out: dict[str, str] = {}
    shared: set[str] = set()
    for ind in industries:
        found = colours.get(ind.name, set())
        if len(found) == 1:
            colour = found.pop()
            if colour in out:
                shared.add(colour)
            out[colour] = ind.industry_id
    # why: a colour two industries share names neither, so its locations stay unmatched instead of going to the last
    return {c: i for c, i in out.items() if c not in shared}


def industry_of(location: ET.Element, names: dict[str, str], colours: dict[str, str]) -> str:
    if location.get("name", "") in names:
        return names[location.get("name", "")]
    block = BLOCK.match(location.get("comment", ""))
    return colours.get(block.group(1).lower(), "") if block else ""


def locations(
    path: Path, names: dict[str, str], colours: dict[str, str], staging: set[str] | None = None
) -> tuple[Found, Found, list[str]] | None:
    if not path.is_file():
        return None
    staged: list[str] = []
    places: dict[str, dict[str, str]] = {}
    tracks: dict[str, dict[str, str]] = {}
    twice: list[str] = []
    twice_tracks: list[str] = []
    for location in operations.root(path).iter("location"):
        on = location.findall("track")
        industry = industry_of(location, names, colours)
        # why: a staging town of the offline parties is not an industry; the owner ruled it out on 2026-12-08
        if not industry and town(location.get("name", "")) in (staging or set()):
            staged.append(location.get("name", ""))
            continue
        # why: a location of no industry counts only when it has a spur; an industry's location counts whatever its tracks
        if not industry and not any(t.get("trackType") == "Spur" for t in on):
            continue
        key = industry or location.get("name", "") or "(no name)"
        if key in places:
            twice.append(key)
        places.setdefault(key, dict(location.attrib))
        for track in on:
            spot = f"{key}/{track.get('name', '')}"
            if spot in tracks:
                twice_tracks.append(spot)
            tracks.setdefault(spot, dict(track.attrib))
    return (places, sorted(twice)), (tracks, sorted(twice_tracks)), sorted(staged)


def ops_locations(
    master: Path, sts_locations: Path, ops: Path
) -> tuple[list[operations.IndustrySheet], tuple[Found, Found, list[str]] | None]:
    industries = operations.read_industry_sheet(master)
    names = {n: i.industry_id for i in industries for n in (i.name, i.public_name) if n}
    colours = industry_colours(industries, sts_locations)
    return industries, locations(ops, names, colours, staging_towns(sts_locations))


def noted(side: Side, note: str, staged: list[str] | None = None) -> list[Side]:
    if side.compared:
        side.note = note + (STAGING_NOTE + ", ".join(staged) if staged else "")
    return [side]


def industry_sides(
    master: Path = INDUSTRY_MASTER, sts_locations: Path = STS_LOCATIONS, ops: Path = OPS_LOCATIONS
) -> list[Side]:
    ops = copy_path(ops)
    industries, found = ops_locations(master, sts_locations, ops)
    want = {i.industry_id: {"name": i.public_name or i.name} for i in industries}
    tool = found[0] if found else None
    side = compare("industry", "Operations Pro locations", ops, want, tool, INDUSTRY_FIELDS)
    return noted(side, INDUSTRY_NOTE, found[2] if found else None)


KIND = Kind("industry", industry_sides)
