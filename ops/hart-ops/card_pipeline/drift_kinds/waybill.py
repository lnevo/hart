"""make drift, waybills: the waybill cards against STS shipments and the CC inventory (docs/data/drift.md)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import NamedTuple

from drift_kinds.core import Found, Kind, Side, compare, rel

from car_fields import field_diffs
from hartlib.ops import operations, spot_waybills, sts_car_codes, waybill_inventory

SNAPSHOT = operations.HART_OPS_DATA / "sts_snapshot"
# why: an STS shipment stands for a load; STS routes the empties itself, so empty-car cards have no shipment
LOADS = ("loaded", "interchange")
# why: the card's via is the road of the offline party; each party station is staged by one road (sts_stations.csv)
ROADS = {"McKees Rocks-PA": "POHC", "Mckeesport-PA": "CSX"}
# why: a card that reaches no offline party says so (card 95), so a blank via is a missing value, not a match
NO_ROAD = "none"
FIELDS = ("via", "from", "to", "spots", "car_type")
Key = tuple[str, str, str]


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def card_ends(card: Mapping[str, str], usage: bool = True) -> tuple[str, str]:
    if card["traffic"] == "interchange":
        return card["route_from"], card["route_to"]
    spot = f"{card['industry']}, {card['usage']}" if usage else card["industry"]
    return (card["route_from"], spot) if card["flow"] == "IN" else (spot, card["route_to"])


def ends_key(start: str, end: str, commodity: str) -> Key:
    return squash(start), squash(end), squash(commodity)


# why: with no STS location for the card's usage, the industry end's track text and the spots are STS's placeholders
def card_want(card: Mapping[str, str], own_location: bool = True) -> tuple[Key, dict[str, str]]:
    start, end = card_ends(card, usage=own_location)
    want = {"via": card["via"], "from": start, "to": end, "car_type": card["car_type"]}
    if card["traffic"] == "industry":
        want["spots"] = card["spots"]
        if not own_location:
            del want["spots"], want["to" if card["flow"] == "IN" else "from"]
    return ends_key(start, end, card["commodity"]), want


def has_own_location(card: Mapping[str, str], places: set[str]) -> bool:
    return card["traffic"] != "industry" or squash(f"{card['industry']}, {card['usage']}") in places


def shipment_has(
    ship: Mapping[str, str], locations: Mapping[str, Mapping[str, str]], car_types: Mapping[str, str]
) -> tuple[Key, dict[str, str]]:
    start = locations.get(ship["loading_location"], {})
    end = locations.get(ship["unloading_location"], {})
    party = end if end.get("station_name") in ROADS and start.get("station_name") not in ROADS else start
    island = start if party is end else end
    has = {
        "via": ROADS.get(party.get("station_name", ""), NO_ROAD),
        "from": start.get("rpt_station", ""),
        "to": end.get("rpt_station", ""),
        "spots": island.get("spot", ""),
        "car_type": car_types.get(ship.get("car_code", ""), ""),
    }
    return ends_key(has["from"], has["to"], ship["commodity"]), has


def match(
    cards: Mapping[str, Mapping[str, str]],
    shipments: Sequence[Mapping[str, str]],
    locations: Mapping[str, Mapping[str, str]],
    car_types: Mapping[str, str],
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], list[str], list[str]]:
    pool: dict[Key, list[tuple[str, dict[str, str]]]] = {}
    for ship in shipments:
        key, has = shipment_has(ship, locations, car_types)
        pool.setdefault(key, []).append((ship["code"], has))
    expected: dict[str, dict[str, str]] = {}
    found: dict[str, dict[str, str]] = {}
    loads = {card_id: card for card_id, card in cards.items() if card["card_kind"] in LOADS}
    # why: STS keeps Shenango as one location (SHEN-COKE-SHIPPING) with no usage; per-usage locations restore the rest
    places = {squash(loc.get("rpt_station", "")) for loc in locations.values()}
    wants = {card_id: card_want(card, has_own_location(card, places)) for card_id, card in loads.items()}
    # why: a card on the wrong road must not take the shipment a later card on the right road matches
    for same_road in (True, False):
        for card_id, (key, want) in wants.items():
            options = pool.get(key, [])
            pick = next((o for o in options if not same_road or o[1]["via"] == want["via"]), None)
            if card_id in expected or pick is None:
                continue
            options.remove(pick)
            expected[card_id], found[card_id] = dict(want), pick[1]
            # why: a car code with no car_type in sts_car_codes.csv (the MOW codes) is not compared
            if not pick[1]["car_type"]:
                expected[card_id].pop("car_type")
    missing = [card_id for card_id in loads if card_id not in expected]
    extra = sorted(code for options in pool.values() for code, _ in options)
    return expected, found, missing, extra


class StsLookup(NamedTuple):
    """The STS rows a shipment is read against: its locations by code and the car type of each car code."""

    locations: Mapping[str, Mapping[str, str]]
    car_types: Mapping[str, str]


def shipment_side(
    name: str,
    path: Path,
    cards: Mapping[str, Mapping[str, str]],
    shipments: Sequence[Mapping[str, str]] | None,
    lookup: StsLookup,
) -> Side:
    side = Side("waybill", name, rel(path))
    if shipments is None:
        side.compared = False
        side.note = "file is missing"
        return side
    empties = sum(1 for c in cards.values() if c["card_kind"] not in LOADS)
    side.note = (
        f"each load card matched to a shipment on shipper, receiver and commodity; the {empties} empty-car cards "
        "have no shipment and are left out; car type through sts_car_codes.csv; a card whose usage has no STS location "
        "of its own (Shenango's one location) is matched on the industry, and its industry end's text and spots are "
        "not compared"
    )
    first: dict[str, Mapping[str, str]] = {}
    for ship in shipments:
        if ship["code"] in first:
            side.duplicates.append(ship["code"])
        first.setdefault(ship["code"], ship)
    side.count = len(shipments)
    side.duplicates.sort()
    expected, found, side.missing, side.extra = match(cards, list(first.values()), lookup.locations, lookup.car_types)
    side.mismatches = [d._asdict() for d in field_diffs(expected, found, {f: f for f in FIELDS})]
    return side


def read_json(path: Path) -> list[dict[str, str]] | None:
    if not path.is_file():
        return None
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError(f"{path}: not a list of rows")
    return [{k: "" if v is None else str(v) for k, v in row.items()} for row in rows]


def text_rows(rows: Mapping[str, object]) -> dict[str, dict[str, str]]:
    return {code: {k: str(v) for k, v in asdict(row).items()} for code, row in rows.items()}  # type: ignore[call-overload]


def inventory_side(path: Path, shipments: Mapping[str, Mapping[str, str]]) -> Side:
    found: Found | None = (waybill_inventory.read(path), []) if path.is_file() else None
    # why: the description is the text on labels already printed, which the owner will not reprint (2026-12-08)
    side = compare("waybill", "CC waybill inventory", path, {code: {} for code in shipments}, found, {})
    if side.compared:
        side.note = (
            "shipment codes against sts_shipments.csv, both ways; the description is the text of labels already "
            "printed and is not compared; pairs, needs, status and sessions are not drift"
        )
    return side


class WaybillPaths(NamedTuple):
    """The files the waybill drift reads."""

    master: Path = spot_waybills.PATH
    sts_shipments: Path = operations.STS_SHIPMENTS
    sts_locations: Path = operations.STS_LOCATIONS
    snapshot: Path = SNAPSHOT
    inventory: Path = waybill_inventory.PATH
    car_codes: Path = sts_car_codes.PATH


def waybill_sides(paths: WaybillPaths = WaybillPaths()) -> list[Side]:
    cards = spot_waybills.read(paths.master)
    car_types = sts_car_codes.car_types(paths.car_codes)
    shipments = text_rows(operations.read_sts_shipments(paths.sts_shipments))
    locations = text_rows(operations.read_sts_locations(paths.sts_locations))
    snap_shipments = read_json(paths.snapshot / "shipments.json")
    snap_locations = {r["code"]: r for r in read_json(paths.snapshot / "locations.json") or []}
    return [
        shipment_side(
            "STS shipments master",
            paths.sts_shipments,
            cards,
            list(shipments.values()),
            StsLookup(locations, car_types),
        ),
        shipment_side(
            "STS shipments (snapshot)",
            paths.snapshot / "shipments.json",
            cards,
            snap_shipments,
            StsLookup(snap_locations, car_types),
        ),
        inventory_side(paths.inventory, shipments),
    ]


KIND = Kind("waybill", waybill_sides)
