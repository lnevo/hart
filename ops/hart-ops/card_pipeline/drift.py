"""make drift: the loco and car masters against their copies, read only (docs/data/drift.md)."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

# why: car_repo first, it puts tools/hartlib/src on sys.path and sets HART_CAR_CARDS_ROOT for the modules below
from car_repo import HART_ROOT, MERGED, OPS, OPS_MERGED, read_rows, row_id

from car_compare import id_drift
from car_fields import NOT_CARS, OPS_FIELDS, OPS_SKIP_TYPES, expected_cars, field_diffs
from car_records import CarRow
from hartlib import operations
from locos import engine_element

LOCO_MASTER = operations.LOCOS_CSV
DECODERPRO = HART_ROOT / "jmri/layouts/hart/roster/roster.xml"
ENGINE_ROSTERS = (operations.ROSTERS["engines"], operations.HART_OPS_DATA / "OperationsEngineRoster.xml")
CAR_ROSTERS = (OPS_MERGED, OPS)
STS_SNAPSHOT = operations.HART_OPS_DATA / "sts_snapshot"
KINDS = ("loco", "car")
ROSTER_LOCO_FIELDS = {"road_name": "roadName", "road_number": "roadNumber", "dcc_address": "dccAddress"}
ENGINE_FIELDS = {"road_name": "roadName", "road_number": "roadNumber", "loco_type": "type"}
MERGED_CAR_FIELDS = {"roster_road": "roadName", "road_number": "roadNumber", "car_type": "type"}
OPS_CAR_FIELDS = {c: a for c, a in OPS_FIELDS.items() if a in ("roadName", "roadNumber")}
LIMIT = 20
# Where a copy comes from, printed with its counts: drift in a copy no step writes is a stale file, not a tool change.
COPY_NOTES = {
    "ops/hart-ops/data/OperationsEngineRoster.xml": (
        "a snapshot no step writes; engine_lookup.py reads it for the loco card text (docs/data/drift.md)"
    ),
    "ops/hart-ops/data/OperationsCarRoster.xml": (
        "written from the merged roster by bin/cars publish (export_operations_roster.py)"
    ),
}
Found = tuple[dict[str, dict[str, str]], list[str]]


@dataclass
class Side:
    kind: str
    name: str
    path: str
    compared: bool = True
    note: str = ""
    count: int = 0
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    mismatches: list[dict[str, str]] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)

    @property
    def drift(self) -> int:
        return len(self.missing) + len(self.extra) + len(self.mismatches) + len(self.duplicates)


def rel(path: Path) -> str:
    try:
        return path.relative_to(HART_ROOT).as_posix()
    except ValueError:
        return str(path)


def compare(
    kind: str,
    name: str,
    path: Path,
    expected: Mapping[str, Mapping[str, str]],
    found: Found | None,
    fields: Mapping[str, str],
    master_ids: set[str] | None = None,
) -> Side:
    side = Side(kind, name, rel(path), note=COPY_NOTES.get(rel(path), ""))
    if found is None:
        side.compared = False
        side.note = "file is missing"
        return side
    tool, side.duplicates = found
    ids = set(expected) if master_ids is None else master_ids
    side.count = len(tool) + len(side.duplicates)
    side.missing, side.extra = id_drift(ids, set(), set(tool))
    side.mismatches = [d._asdict() for d in field_diffs(expected, tool, fields)]
    return side


def attrs_by_id(path: Path, tag: str) -> Found | None:
    if not path.is_file():
        return None
    out: dict[str, dict[str, str]] = {}
    duplicates = []
    for element in ET.parse(path).getroot().iter(tag):
        key = element.get("id", "")
        if key in out or not key:
            duplicates.append(key or "(no id)")
        out.setdefault(key, dict(element.attrib))
    out.pop("", None)
    if tag == "locomotive":
        for attrs in out.values():
            attrs["dccAddress"] = number(attrs.get("dccAddress", ""))
    return out, sorted(duplicates)


def number(text: str) -> str:
    text = text.strip()
    return str(int(text)) if text.isdigit() else text


def roster_want(row: Mapping[str, str]) -> dict[str, str]:
    want = {attr: row[col].strip() for col, attr in ROSTER_LOCO_FIELDS.items()}
    want["dccAddress"] = number(want["dccAddress"])
    return want


def loco_sides(
    master: Path = LOCO_MASTER, decoderpro: Path = DECODERPRO, engine_rosters: tuple[Path, ...] = ENGINE_ROSTERS
) -> list[Side]:
    rows = [asdict(loco) for loco in operations.read_locos(master).values()]
    by_roster = {row["roster_id"]: roster_want(row) for row in rows}
    roster_fields = {a: a for a in ROSTER_LOCO_FIELDS.values()}
    sides = [
        compare(
            "loco", "DecoderPro roster", decoderpro, by_roster, attrs_by_id(decoderpro, "locomotive"), roster_fields
        )
    ]
    engines = {attrs["id"]: attrs for attrs in map(engine_element, rows)}
    for path in engine_rosters:
        tool = attrs_by_id(path, "engine")
        sides.append(compare("loco", "Operations Pro engines", path, engines, tool, ENGINE_FIELDS))
    return sides


def car_sides(rows: list[CarRow], merged: Path = MERGED, rosters: tuple[Path, ...] = CAR_ROSTERS) -> list[Side]:
    cars = [r for r in rows if row_id(r) and (r.get("car_type") or "").strip() not in NOT_CARS]
    expected = expected_cars(cars, OPS_SKIP_TYPES)
    ids = {row_id(r) for r in cars}

    def tool(path: Path) -> Found | None:
        return attrs_by_id(path, "car")

    sides = [compare("car", "Merged car roster (built)", merged, expected, tool(merged), MERGED_CAR_FIELDS, ids)]
    for path in rosters:
        sides.append(compare("car", "Operations Pro cars", path, expected, tool(path), OPS_CAR_FIELDS, ids))
    return sides


def sts_sides(snapshot: Path = STS_SNAPSHOT) -> list[Side]:
    files = sorted(p.stem for p in snapshot.glob("*.json")) if snapshot.is_dir() else []
    note = "the snapshot holds no cars or locos (" + (", ".join(files) or "no snapshot") + ")"
    return [Side(kind, "STS", rel(snapshot), compared=False, note=note) for kind in KINDS]


def totals(sides: list[Side], kind: str) -> dict[str, int]:
    mine = [s for s in sides if s.kind == kind and s.compared]
    return {
        "not_compared": sum(1 for s in sides if s.kind == kind and not s.compared),
        "duplicates": sum(len(s.duplicates) for s in mine),
        "missing": sum(len(s.missing) for s in mine),
        "extra": sum(len(s.extra) for s in mine),
        "mismatches": sum(len(s.mismatches) for s in mine),
    }


def summary(sides: list[Side]) -> dict[str, object]:
    out: dict[str, object] = {kind: totals(sides, kind) for kind in KINDS}
    out["sides"] = [asdict(s) | {"drift": s.drift} for s in sides]
    return out


def listed(values: list[str], show_all: bool) -> str:
    shown = values if show_all else values[:LIMIT]
    more = f" +{len(values) - len(shown)} more (--all)" if len(values) > len(shown) else ""
    return (" ".join(shown) + more).strip()


def report(sides: list[Side], show_all: bool = False) -> list[str]:
    lines = ["Drift of the loco and car masters (identity fields only; session state is not drift)"]
    for side in sides:
        lines.append(f"\n{side.kind}: {side.name} ({side.path})")
        if not side.compared:
            lines.append(f"  Not compared: {side.note}")
            continue
        if side.note:
            lines.append(f"  About this copy: {side.note}")
        lines.append(f"  Records there: {side.count}")
        lines.append(f"  Missing there: {len(side.missing)} {listed(side.missing, show_all)}".rstrip())
        lines.append(f"  Not in the master: {len(side.extra)} {listed(side.extra, show_all)}".rstrip())
        if side.duplicates:
            lines.append(f"  Listed twice or with no id: {len(side.duplicates)} {listed(side.duplicates, show_all)}")
        lines.append(f"  Field differences: {len(side.mismatches)}")
        shown = side.mismatches if show_all else side.mismatches[:LIMIT]
        lines += [f"    {d['car_id']} {d['field']}: master={d['repo']!r} there={d['tool']!r}" for d in shown]
        if len(side.mismatches) > len(shown):
            lines.append(f"    +{len(side.mismatches) - len(shown)} more (--all)")
    for kind in KINDS:
        t = totals(sides, kind)
        lines.append(
            f"\nTotal {kind}s: {t['missing']} missing, {t['extra']} not in the master, {t['mismatches']} field differences, "
            f"{t['duplicates']} listed twice, {t['not_compared']} copies not compared"
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The loco and car masters against their copies, read only.")
    parser.add_argument("--json", metavar="FILE", help="write the JSON summary to FILE (- prints it instead of text)")
    parser.add_argument("--all", action="store_true", help="list every record, not the first 20")
    args = parser.parse_args(argv)
    try:
        rows, _ = read_rows()
        sides = loco_sides() + car_sides(rows) + sts_sides()
        data = json.dumps(summary(sides), indent=2) + "\n"
        if args.json and args.json != "-":
            Path(args.json).write_text(data, encoding="utf-8")
    except (OSError, KeyError, ValueError, ET.ParseError, operations.OpsDataError) as err:
        print(f"drift: {err!r}", file=sys.stderr)
        return 2
    sys.stdout.write(data if args.json == "-" else "\n".join(report(sides, args.all)) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
