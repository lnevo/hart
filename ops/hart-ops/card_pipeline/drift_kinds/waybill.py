"""make drift, waybills: the waybill cards against STS shipments and the CC inventory (docs/data/drift.md)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

from drift_kinds.core import Found, Kind, Side, compare, rel

from car_fields import field_diffs
from hartlib import operations, spot_waybills, waybill_inventory

SNAPSHOT = operations.HART_OPS_DATA / "sts_snapshot"
# why: an STS shipment stands for a load; STS routes the empties itself, so empty-car cards have no shipment
LOADS = ("loaded", "interchange")
# why: STS names a car code, the master a car type; FC (flatcar, center beam) carries the coil traffic, read as Coil Car
CAR_TYPES = {
    "XM": "Boxcar",
    "FC": "Coil Car",
    "FM": "Flat Car",
    "GA": "Gondola",
    "HK": "Hopper",
    "HM": "Hopper",
    "HT": "Hopper",
    "HC": "Covered Hopper",
    "HP": "Covered Hopper",
    "TA": "Tank Car",
    "RM": "Reefer",
}
# why: the card's via is the road of the offline party; each party station is staged by one road (sts_stations.csv)
ROADS = {"McKees Rocks-PA": "POHC", "Mckeesport-PA": "CSX"}
FIELDS = ("car_type", "via", "from", "to", "spots")
Key = tuple[str, str, str]


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def card_ends(card: Mapping[str, str]) -> tuple[str, str]:
    if card["traffic"] == "interchange":
        return card["route_from"], card["route_to"]
    spot = f"{card['industry']}, {card['usage']}"
    return (card["route_from"], spot) if card["flow"] == "IN" else (spot, card["route_to"])


def card_want(card: Mapping[str, str]) -> tuple[Key, dict[str, str]]:
    start, end = card_ends(card)
    want = {"car_type": card["car_type"], "via": card["via"], "from": start, "to": end}
    if card["traffic"] == "industry":
        want["spots"] = card["spots"]
    return (squash(start), squash(end), squash(card["commodity"])), want


def shipment_has(ship: Mapping[str, str], locations: Mapping[str, Mapping[str, str]]) -> tuple[Key, dict[str, str]]:
    start = locations.get(ship["loading_location"], {})
    end = locations.get(ship["unloading_location"], {})
    party = end if end.get("station_name") in ROADS and start.get("station_name") not in ROADS else start
    island = start if party is end else end
    has = {
        "car_type": CAR_TYPES.get(ship["car_code"], ship["car_code"]),
        "via": ROADS.get(party.get("station_name", ""), ""),
        "from": start.get("rpt_station", ""),
        "to": end.get("rpt_station", ""),
        "spots": island.get("spot", ""),
    }
    return (squash(has["from"]), squash(has["to"]), squash(ship["commodity"])), has


def match(
    cards: Mapping[str, Mapping[str, str]],
    shipments: Sequence[Mapping[str, str]],
    locations: Mapping[str, Mapping[str, str]],
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], list[str], list[str]]:
    pool: dict[Key, list[tuple[str, dict[str, str]]]] = {}
    for ship in shipments:
        key, has = shipment_has(ship, locations)
        pool.setdefault(key, []).append((ship["code"], has))
    expected: dict[str, dict[str, str]] = {}
    found: dict[str, dict[str, str]] = {}
    missing = []
    for card_id, card in cards.items():
        if card["card_kind"] not in LOADS:
            continue
        key, want = card_want(card)
        options = pool.get(key, [])
        if not options:
            missing.append(card_id)
            continue
        pick = next((o for o in options if o[1]["via"] == want["via"]), options[0])
        options.remove(pick)
        expected[card_id], found[card_id] = want, pick[1]
    extra = sorted(code for options in pool.values() for code, _ in options)
    return expected, found, missing, extra


def shipment_side(
    name: str,
    path: Path,
    cards: Mapping[str, Mapping[str, str]],
    shipments: Sequence[Mapping[str, str]] | None,
    locations: Mapping[str, Mapping[str, str]],
) -> Side:
    side = Side("waybill", name, rel(path))
    if shipments is None:
        side.compared = False
        side.note = "file is missing"
        return side
    empties = sum(1 for c in cards.values() if c["card_kind"] not in LOADS)
    side.note = (
        f"each load card matched to a shipment on shipper, receiver and commodity; the {empties} empty-car cards "
        "have no shipment and are left out"
    )
    first: dict[str, Mapping[str, str]] = {}
    for ship in shipments:
        if ship["code"] in first:
            side.duplicates.append(ship["code"])
        first.setdefault(ship["code"], ship)
    side.count = len(shipments)
    side.duplicates.sort()
    expected, found, side.missing, side.extra = match(cards, list(first.values()), locations)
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
    want = {code: {"description": ship["description"]} for code, ship in shipments.items()}
    side = compare("waybill", "CC waybill inventory", path, want, found, {"description": "description"})
    if side.compared:
        side.note = "shipment codes against sts_shipments.csv; pairs, needs, status and sessions are not drift"
    return side


def waybill_sides(
    master: Path = spot_waybills.PATH,
    sts_shipments: Path = operations.STS_SHIPMENTS,
    sts_locations: Path = operations.STS_LOCATIONS,
    snapshot: Path = SNAPSHOT,
    inventory: Path = waybill_inventory.PATH,
) -> list[Side]:
    cards = spot_waybills.read(master)
    shipments = text_rows(operations.read_sts_shipments(sts_shipments))
    locations = text_rows(operations.read_sts_locations(sts_locations))
    snap_shipments = read_json(snapshot / "shipments.json")
    snap_locations = {r["code"]: r for r in read_json(snapshot / "locations.json") or []}
    return [
        shipment_side("STS shipments master", sts_shipments, cards, list(shipments.values()), locations),
        shipment_side("STS shipments (snapshot)", snapshot / "shipments.json", cards, snap_shipments, snap_locations),
        inventory_side(inventory, shipments),
    ]


KIND = Kind("waybill", waybill_sides)
