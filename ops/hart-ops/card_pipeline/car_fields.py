"""Field differences between the car repository and each tool file, shared by compare and sync.

The expected value is what build_merged_car_roster.manifest_to_car makes from the row, so road code,
number, type, length and colour are normalised exactly as the roster build does. A field is compared
only when its repository column is filled in: manifest_to_car's defaults (40 or 90 ft, default
weights) are not repository facts. Not compared: weight and weightTons, location, load, destination
and position (STS owns them, ADR-016), the out-of-service flag (ADR-015, reported on its own) and the
STS AAR code (derived from several rules, not one field). Operations Pro's car type is left out: it
follows the STS car code, not car_type (archive/history/docs/ops/OPSPRO_MAPPING.md, D14), and no writer code in the
repository derives it.
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from pathlib import Path

from car_ops_roster import ops_car_attrs
from car_records import CarRow, FieldDiff, FieldTarget
from car_repo import as_fields

# Repository column -> the attribute the tool's writer sets.
ROSTER_FIELDS = {
    "roster_road": "roadName",
    "road_number": "roadNumber",
    "car_type": "type",
    "roster_length_ft": "length",
    "color": "color",
}
OPS_FIELDS = {c: a for c, a in ROSTER_FIELDS.items() if a != "type"}
DIFF_LIMIT = 20
# The roster build skips only locomotives, so Operations Pro is compared for every other type.
OPS_SKIP_TYPES: frozenset[str] = frozenset()
NOT_CARS = ("Locomotive", "Streetcar")


def expected_cars(rows: list[CarRow], skip_types: AbstractSet[str]) -> dict[str, dict[str, str]]:
    """Roster attributes the build makes from each repository row, keyed by roster id.

    An attribute whose repository column is blank is dropped, not defaulted.
    """
    from build_merged_car_roster import manifest_to_car, normalize_roster_type
    from engine_lookup import is_locomotive_row

    out = {}
    for row in rows:
        fields = as_fields(row)
        ctype = (row.get("car_type") or "").strip()
        if is_locomotive_row(fields) or ctype in NOT_CARS:
            continue
        if normalize_roster_type(ctype) in skip_types or ctype in skip_types:
            continue
        attrs = manifest_to_car(fields)
        if not attrs:
            continue
        for column, attr in ROSTER_FIELDS.items():
            if attr != "roadName" and not (fields.get(column) or "").strip():
                attrs.pop(attr, None)
        out[attrs["id"]] = attrs
    return out


def field_diffs(
    expected: Mapping[str, Mapping[str, str]],
    tool: Mapping[str, Mapping[str, str]],
    fields: Mapping[str, str],
    blank_is_value: bool = False,
) -> list[FieldDiff]:
    """The differing fields of cars in both, over the mapped fields only.

    A field the repository leaves blank is skipped (the roster build keeps the tool's), unless blank_is_value.
    """
    diffs: list[FieldDiff] = []
    for cid in sorted(expected.keys() & tool.keys()):
        for attr in fields.values():
            want = (expected[cid].get(attr) or "").strip()
            have = (tool[cid].get(attr) or "").strip()
            if (want or blank_is_value) and want != have:
                diffs.append(FieldDiff(cid, attr, want, have))
    return diffs


def print_diffs(diffs: list[FieldDiff], show_all: bool) -> None:
    print(f"  Field differences: {len(diffs)}")
    shown = diffs if show_all else diffs[:DIFF_LIMIT]
    for cid, field, want, have in shown:
        print(f"    {cid} {field}: repo={want!r} tool={have!r}")
    if len(diffs) > len(shown):
        print(f"    +{len(diffs) - len(shown)} more (--all)")


def field_targets(rows: list[CarRow], ops_path: Path) -> list[FieldTarget]:
    """Each tool file compared field by field, in print order.

    compare prints these and sync applies them, so both read the same differences. The STS is
    compared live (car_live_sts), not through the retired seed copies.
    """
    return [
        FieldTarget(
            "ops",
            "Operations Pro fields (OperationsCarRoster.xml, type left out)",
            ops_path,
            lambda: field_diffs(expected_cars(rows, OPS_SKIP_TYPES), ops_car_attrs(ops_path), OPS_FIELDS),
        )
    ]
