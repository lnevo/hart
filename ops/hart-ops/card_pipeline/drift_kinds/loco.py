"""make drift, locos: locos.csv against DecoderPro and Operations Pro (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path

from drift_kinds.core import Found, Kind, Side, attrs_by_id, compare, copy_path

from car_repo import HART_ROOT
from hartops import operations
from locos import engine_element

LOCO_MASTER = operations.LOCOS_CSV
DECODERPRO = HART_ROOT / "jmri/layouts/hart/roster/roster.xml"
ENGINE_ROSTERS = (operations.ROSTERS["engines"],)
ROSTER_LOCO_FIELDS = {"road_name": "roadName", "road_number": "roadNumber", "dcc_address": "dccAddress"}
ENGINE_FIELDS = {"road_name": "roadName", "road_number": "roadNumber", "loco_type": "type"}


def number(text: str) -> str:
    text = text.strip()
    return str(int(text)) if text.isdigit() else text


def roster_attrs(path: Path) -> Found | None:
    found = attrs_by_id(path, "locomotive")
    if found is not None:
        for attrs in found[0].values():
            attrs["dccAddress"] = number(attrs.get("dccAddress", ""))
    return found


def roster_want(row: Mapping[str, str]) -> dict[str, str]:
    want = {attr: row[col].strip() for col, attr in ROSTER_LOCO_FIELDS.items()}
    want["dccAddress"] = number(want["dccAddress"])
    return want


def loco_sides(
    master: Path = LOCO_MASTER, decoderpro: Path = DECODERPRO, engine_rosters: tuple[Path, ...] = ENGINE_ROSTERS
) -> list[Side]:
    decoderpro = copy_path(decoderpro)
    rows = [asdict(loco) for loco in operations.read_locos(master).values()]
    by_roster = {row["roster_id"]: roster_want(row) for row in rows}
    roster_fields = {a: a for a in ROSTER_LOCO_FIELDS.values()}
    sides = [compare("loco", "DecoderPro roster", decoderpro, by_roster, roster_attrs(decoderpro), roster_fields)]
    engines = {attrs["id"]: attrs for attrs in map(engine_element, rows)}
    for path in map(copy_path, engine_rosters):
        tool = attrs_by_id(path, "engine")
        sides.append(compare("loco", "Operations Pro engines", path, engines, tool, ENGINE_FIELDS))
    return sides


KIND = Kind("loco", loco_sides)
