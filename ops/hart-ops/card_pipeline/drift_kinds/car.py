"""make drift, cars: image_metadata.csv against the merged and Operations Pro rosters (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

from pathlib import Path

from drift_kinds.core import Found, Kind, Side, attrs_by_id, compare, copy_path

from car_fields import NOT_CARS, OPS_FIELDS, OPS_SKIP_TYPES, expected_cars
from car_records import CarRow
from car_repo import MERGED, OPS, OPS_MERGED, read_rows, row_id

CAR_ROSTERS = (OPS_MERGED, OPS)
MERGED_CAR_FIELDS = {"roster_road": "roadName", "road_number": "roadNumber", "car_type": "type"}
OPS_CAR_FIELDS = {c: a for c, a in OPS_FIELDS.items() if a in ("roadName", "roadNumber")}


def car_sides(rows: list[CarRow], merged: Path = MERGED, rosters: tuple[Path, ...] = CAR_ROSTERS) -> list[Side]:
    merged = copy_path(merged)
    cars = [r for r in rows if row_id(r) and (r.get("car_type") or "").strip() not in NOT_CARS]
    expected = expected_cars(cars, OPS_SKIP_TYPES)
    ids = {row_id(r) for r in cars}

    def tool(path: Path) -> Found | None:
        return attrs_by_id(path, "car")

    sides = [compare("car", "Merged car roster (built)", merged, expected, tool(merged), MERGED_CAR_FIELDS, ids)]
    for path in map(copy_path, rosters):
        sides.append(compare("car", "Operations Pro cars", path, expected, tool(path), OPS_CAR_FIELDS, ids))
    return sides


def master_sides() -> list[Side]:
    rows, _ = read_rows()
    return car_sides(rows)


KIND = Kind("car", master_sides)
