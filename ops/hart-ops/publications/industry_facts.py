"""Each island industry's spots, traffic, parties and history, from the masters (rulings 7 and 8 of 2026-11-28).

The crew master (ops/hart-ops/data/crew.json) keeps only its own fields for an industry: colour, map, track, who
serves it and its operating note. Everything else the spot sheet and the operator sheet print comes from here:

- spots(industry_id): one row per STS location of the industry (sts_locations.csv: its spot and usage), then its
  off-spot and storage spots (spot_assignments.csv, which STS has no location for). A row's cars are
  spot_assignments.csv's for that usage; what comes in and goes out is the STS commodity of each shipment
  (sts_shipments.csv) that unloads or loads there.
- traffic(industry_id): the industry's commodities in and out with their STS car codes, as one sentence.
- parties(station): the offline shippers and receivers of the island industries at one STS party station
  (McKees Rocks-PA, Mckeesport-PA), as STS prints them (rpt_station). Interchange (IX-) shipments are left out:
  they pass the island and are no island industry's suppliers or customers. through_parties(station) gives those.
- history(industry_id): the texts of industry_history.csv's verified rows, in line order. Public text prints only
  these; rows from STS only or unverified stay in the file (ruling 31 of 2026-11-29).

An industry's locations are the ones whose STS remarks are its name (industries.csv), off the Staging tracks. The commodity names are
STS's own (description), from the snapshot's commodities.json, since STS's commodities have no master in the repo.

The masters come through hartops.operations, but spot_assignments.csv, which has no hartlib reader yet. Standard
library and hartlib only: crew_master imports this module, and hartops.map_revision imports crew_master; importing it
puts this checkout's tools/hartlib/src on sys.path.
"""

from __future__ import annotations

import csv
import dataclasses
import json
import re
import sys
from functools import cache
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

use("ops/lib")
from hartops import operations  # noqa: E402

REPO = REPO_ROOT
DATA = REPO / "ops/hart-ops/data"
INDUSTRIES, HISTORY, USAGES = operations.INDUSTRIES, operations.INDUSTRY_HISTORY, operations.SPOT_USAGES
LOCATIONS, SHIPMENTS = operations.STS_LOCATIONS, operations.STS_SHIPMENTS
SPOTS = DATA / "spot_assignments.csv"
CUSTOMERS = DATA / "customers.csv"
LOGOS = DATA.parent / "operator_logos/party_logo_map.json"
# Logo files that are only the company's name in small type: the site's waybill sets the name itself.
NAME_ONLY = {
    "hillman_coal",
    "metal_service_co",
    "michigan_limestone",
    "pittsburgh_forge",
    "r_p_coal",
    "washington_steel",
}
COMMODITIES = DATA / "sts_snapshot/commodities.json"

# The usages STS has no location for: cars wait or are stored there and carry no load.
IDLE_USAGES = ("off spot", "storage")


class FactsError(ValueError):
    """A master does not give a fact the sheets need; the message names the file and the record."""


class Spot(NamedTuple):
    """One row of an industry's spot table. inbound and outbound are STS commodity names; () for none."""

    spot: str
    usage: str  # the label spot_usages.csv gives the usage (Pellet Unloading)
    cars: tuple[str, ...]
    inbound: tuple[str, ...]
    outbound: tuple[str, ...]
    idle: str  # "" for a working spot, else the usage of IDLE_USAGES (off spot, storage)


def assignments() -> list[dict[str, str]]:
    with SPOTS.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@cache
def _tables() -> tuple:
    return (
        operations.read_industry_sheet(INDUSTRIES),
        [dataclasses.asdict(r) for r in operations.read_sts_locations(LOCATIONS).values()],
        [dataclasses.asdict(r) for r in operations.read_sts_shipments(SHIPMENTS).values()],
        assignments(),
        operations.read_spot_usages(USAGES),
        operations.read_industry_history(HISTORY, INDUSTRIES),
        json.loads(COMMODITIES.read_text(encoding="utf-8")),
    )


def _industry(industry_id: str) -> operations.IndustrySheet:
    for row in _tables()[0]:
        if row.industry_id == industry_id:
            return row
    raise FactsError(f"{INDUSTRIES.name}: no industry {industry_id!r}")


def _commodity(code: str) -> str:
    for c in _tables()[6]:
        if c["code"] == code:
            return c["description"]
    raise FactsError(f"{COMMODITIES.relative_to(REPO)}: no commodity {code!r}")


def _unique(items) -> tuple[str, ...]:
    return tuple(dict.fromkeys(i for i in items if i))


def _spot_numbers(text: str) -> list[int]:
    out: list[int] = []
    for part in text.replace(" ", "").split(","):
        lo, _, hi = part.partition("-")
        if lo.isdigit():
            out += list(range(int(lo), int(hi or lo) + 1))
    return out


def format_spots(nums: list[int]) -> str:
    """[1, 2, 3, 5] -> '1-3, 5'."""
    nums = sorted(set(nums))
    parts: list[str] = []
    for n in nums:
        if parts and n == int(parts[-1].split("-")[-1]) + 1:
            parts[-1] = f"{parts[-1].split('-')[0]}-{n}"
        else:
            parts.append(str(n))
    return ", ".join(parts)


def car_types(cell: str) -> tuple[str, ...]:
    """spot_assignments.csv's Cars Applicable as the sheets print it: a loaded, empty or coal hopper is a Hopper."""

    def one(raw: str) -> str:
        name = " ".join(raw.split())
        low = name.lower()
        return "Hopper" if "hopper" in low and any(k in low for k in ("loaded", "empty", "coal")) else name

    return _unique(one(p) for p in cell.split(";"))


def locations(industry_id: str) -> list[dict[str, str]]:
    """The STS locations of the industry (remarks is its name, on a track that is not a party station's
    Staging track: Kosmos Cement (Canton, OH) is a supplier of Kosmos Cement Co.), in sts_locations.csv's order."""
    name = _industry(industry_id).name
    return [r for r in _tables()[1] if r["remarks"] == name and r["track"] != "Staging"]


def _usage_label(usage: str) -> str:
    label = _tables()[4].get(usage.lower())
    if label is not None:
        return label
    raise FactsError(f"{USAGES.name}: no label for the usage {usage!r}")


def _usage(loc: dict[str, str]) -> str:
    """'Aristech Chemical Corp., Pellet Unload' -> 'Pellet Unload': the usage STS prints after the company."""
    name, sep, usage = loc["rpt_station"].rpartition(", ")
    if not sep or not usage:
        raise FactsError(f"{LOCATIONS.name}: {loc['code']}'s rpt_station {loc['rpt_station']!r} names no usage")
    return usage


def _industry_shipments() -> list[dict[str, str]]:
    return [s for s in _tables()[2] if not s["code"].startswith("IX-")]


def spots(industry_id: str) -> list[Spot]:
    """The industry's spot table, by first spot number. A FactsError names a location whose spot disagrees with
    spot_assignments.csv, a usage either file gives that the other has no spot for, two locations of one usage, or a
    blank or non-numeric spot cell in either file. An industry with no row in spot_assignments.csv has no numbered
    spots and no spot table; its FactsError names the industry and its locations."""
    assigned: dict[str, list[dict[str, str]]] = {}
    for row in _tables()[3]:
        if row["industry_id"] == industry_id:
            if not (row.get("Spot #") or "").strip().isdigit():
                raise FactsError(
                    f"{SPOTS.name}: {industry_id} {row['Usage'].strip()} has Spot # "
                    f"{row.get('Spot #')!r}, not a whole number"
                )
            assigned.setdefault(row["Usage"].strip(), []).append(row)
    if not assigned:
        locs = ", ".join(f"{loc['code']} (spot {loc['spot']!r})" for loc in locations(industry_id)) or "none"
        raise FactsError(
            f"{SPOTS.name}: {industry_id} ({_industry(industry_id).name}) has no row, so it has no "
            f"numbered spots and no spot table; its STS locations: {locs}"
        )
    ships = _industry_shipments()
    out: list[Spot] = []
    seen: dict[str, str] = {}  # usage: the location code that gave it
    for loc in locations(industry_id):
        usage = _usage(loc)
        if usage in seen:
            raise FactsError(
                f"{LOCATIONS.name}: {seen[usage]} and {loc['code']} both give {industry_id} the usage "
                f"{usage}; spot_assignments.csv keys spots by usage, so each needs its own"
            )
        seen[usage] = loc["code"]
    for loc in locations(industry_id):
        usage = _usage(loc)
        if not _spot_numbers(loc["spot"]):
            raise FactsError(f"{LOCATIONS.name}: {loc['code']} has spot {loc['spot']!r}, which names no spot number")
        rows = assigned.pop(usage, None)
        if rows is None:
            raise FactsError(f"{SPOTS.name}: {industry_id} has no spot for STS location {loc['code']} ({usage})")
        nums = _spot_numbers(loc["spot"])
        if sorted(nums) != sorted(int(r["Spot #"]) for r in rows):
            raise FactsError(
                f"{LOCATIONS.name}: {loc['code']} is spot {loc['spot']!r}, but {SPOTS.name} gives "
                f"{industry_id} {usage} spots {format_spots([int(r['Spot #']) for r in rows])}"
            )
        out.append(
            Spot(
                loc["spot"],
                _usage_label(usage),
                _unique(c for r in rows for c in car_types(r["Cars Applicable"])),
                _unique(_commodity(s["commodity"]) for s in ships if s["unloading_location"] == loc["code"]),
                _unique(_commodity(s["commodity"]) for s in ships if s["loading_location"] == loc["code"]),
                "",
            )
        )
    for usage, rows in assigned.items():
        if usage.lower() not in IDLE_USAGES:
            raise FactsError(f"{SPOTS.name}: {industry_id} {usage} has no STS location in {LOCATIONS.name}")
        out.append(
            Spot(
                format_spots([int(r["Spot #"]) for r in rows]),
                _usage_label(usage),
                _unique(c for r in rows for c in car_types(r["Cars Applicable"])),
                (),
                (),
                usage.lower(),
            )
        )
    return sorted(out, key=lambda s: _spot_numbers(s.spot)[0])


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _lower(name: str) -> str:
    """'Plastic Pellets' -> 'plastic pellets'; a word in capitals (LPG) keeps them."""
    return " ".join(w if w.isupper() and len(w) > 1 else w.lower() for w in name.split())


def traffic(industry_id: str) -> str:
    """'Plastic pellets (HP) and process chemicals (TA) in; plastic resins (XM) out.' from the industry's STS
    shipments: each commodity once, with the car codes STS asks for it, in sts_shipments.csv's order. An industry
    that ships nothing sends its empties out."""
    codes = {loc["code"] for loc in locations(industry_id)}
    ships = _industry_shipments()

    def side(col: str) -> list[str]:
        cars: dict[str, list[str]] = {}
        for s in ships:
            if s[col] in codes:
                cars.setdefault(_commodity(s["commodity"]), [])
                if s["car_code"] not in cars[_commodity(s["commodity"])]:
                    cars[_commodity(s["commodity"])].append(s["car_code"])
        return [f"{_lower(name)} ({'/'.join(c)})" for name, c in cars.items()]

    inbound, outbound = side("unloading_location"), side("loading_location")
    text = (
        f"{_and(inbound)} in; {_and(outbound) if outbound else 'empties'} out." if inbound else f"{_and(outbound)} out."
    )
    return text[0].upper() + text[1:]


def _party_names(station: str, here: str, ships: list[dict[str, str]]) -> list[str]:
    """Who loads or unloads (here) those shipments at the station, as STS prints them, sorted by name."""
    locs = {r["code"]: r for r in _tables()[1]}
    if not any(r["station_name"] == station for r in locs.values()):
        raise FactsError(f"{LOCATIONS.name}: no location at the station {station!r}")
    found = _unique(
        locs[s[here]]["rpt_station"] or locs[s[here]]["remarks"]
        for s in ships
        if locs[s[here]]["station_name"] == station
    )
    return sorted(found, key=lambda n: re.sub(r"[^a-z0-9 ]", "", n.lower()))


def parties(station: str) -> tuple[list[str], list[str]]:
    """(suppliers, customers) of the island industries at one STS station."""
    island = {loc["code"] for row in _tables()[0] for loc in locations(row.industry_id)}
    ships = _industry_shipments()
    return (
        _party_names(station, "loading_location", [s for s in ships if s["unloading_location"] in island]),
        _party_names(station, "unloading_location", [s for s in ships if s["loading_location"] in island]),
    )


def through_parties(station: str) -> tuple[list[str], list[str]]:
    """(shippers, receivers) at one STS station whose cars only pass the island: the interchange (IX-) shipments."""
    ships = [s for s in _tables()[2] if s["code"].startswith("IX-")]
    return _party_names(station, "loading_location", ships), _party_names(station, "unloading_location", ships)


def customers() -> dict[str, dict]:
    """Each shipper and receiver, offsite by the name STS prints and local by its industry name: its facts
    (customers.csv), its logo, and a waybill for each shipment as the CC/WB form prints it: the empty bill where it
    loads, the freight bill where it unloads. Both carry its own logo."""
    locs = {r["code"]: r for r in _tables()[1]}
    facts = operations.read_customers(CUSTOMERS)
    logos = json.loads(LOGOS.read_text(encoding="utf-8"))["by_party"]
    local_ids = {r.name: r.industry_id for r in _tables()[0]}

    def station(loc: dict[str, str]) -> str:
        return loc["rpt_station"] or loc["remarks"] or loc["station_name"]

    out: dict[str, dict] = {}
    for s in _tables()[2]:
        ends = {"ships": locs[s["loading_location"]], "receives": locs[s["unloading_location"]]}
        for way, here in ends.items():
            offsite = here["track"] == "Staging"
            name = station(here) if offsite else here["remarks"]
            if not offsite and name not in local_ids:
                continue
            other = ends["receives" if way == "ships" else "ships"]
            if name not in out:
                row = facts.get(name, {})
                out[name] = {k: row[k] for k in ("about", "today", "url") if row.get(k)}
                logo = Path(logos.get(name, "")).stem if offsite else local_ids[name]
                if logo and logo not in NAME_ONLY:
                    out[name]["logo"] = logo
                out[name]["bills"] = []
            spot = ("IN" if way == "ships" else "OUT") if offsite else here["spot"]
            out[name]["bills"].append(
                {
                    "way": way,
                    "code": s["code"],
                    "to": here["code"],
                    "station": station(here),
                    "spot": f"{here['track'].upper()} · {spot}",
                    "color": here["color"].removeprefix("medium"),
                    "car": s["car_code"],
                    "load": _commodity(s["commodity"]),
                    "other": station(other),
                    "from": other["code"],
                }
            )
    return dict(sorted(out.items()))


def history(industry_id: str) -> list[str]:
    """The texts of the industry's verified history rows, in line order."""
    _industry(industry_id)
    return [r.text for r in _tables()[5].get(industry_id, []) if r.verified == "yes"]


def car_names(items: tuple[str, ...]) -> str:
    return ", ".join(items) or "Empty cars"
