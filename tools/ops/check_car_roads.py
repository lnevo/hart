#!/usr/bin/env python3
"""Check the road columns of the car master image_metadata.csv against roads.csv (data review, ruling 15).

``reporting_marks`` is what is painted on the car and stays as painted. ``roster_road`` is the roster's road code for
those marks, so it must be the roads.csv ``road`` whose ``marks`` are the car's marks, or whose code is the marks,
or one of whose ``car_spellings`` is the marks (upper case). This check fails a row where it is not, a row with a
``roster_id`` and no ``roster_road`` or the other way round, and a ``roster_id`` on two rows. The road name a card
or roster shows is roads.csv's, never a column of the car master.

A gap the owner has yet to decide is in ``REPORTED``: printed on every run, not a failure. An entry there that is no
longer a gap fails, so the list cannot go stale. It writes nothing.

    python3 tools/ops/check_car_roads.py
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import operations, paths  # noqa: E402

ROOT = paths.REPO_ROOT
MASTER = ROOT / "ops/hart-ops/data/image_metadata.csv"
ROADS = operations.ROADS_CSV

# roster_id -> why its road is a known gap. Owner questions of the data review, lane R6; remove an entry once settled.
REPORTED: dict[str, str] = {
    "RMLI2018": "marks RMLI have no roads.csv row; add road RMLI, or name the road the car belongs to",
    "RMP50": "marks RMP have no roads.csv row; add road RMP, or name the road the car belongs to",
}


def codes_for(marks: str, roads: operations.Roads) -> set[str]:
    """The roads.csv codes the painted marks name: by marks, else by code, else by a car spelling."""
    m = marks.strip()
    if not m:
        return set()
    found = {code for code, shown in roads.display.items() if shown == m}
    if not found and m in roads.codes:
        found = {m}
    if not found and m.upper() in roads.car_aliases:
        found = {roads.car_aliases[m.upper()]}
    return found


def problems(rows: list[dict[str, str]], roads: operations.Roads) -> list[tuple[str, str]]:
    """(row id, problem) for every row whose road columns disagree with roads.csv or whose roster_id repeats."""
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for r in rows:
        rid, road, marks = r["roster_id"].strip(), r["roster_road"].strip(), r["reporting_marks"]
        where = rid or r["source_image"]
        if rid in seen:
            found.append((where, "roster_id is on two rows"))
        if rid:
            seen.add(rid)
        if bool(rid) != bool(road):
            found.append((where, "roster_id and roster_road must both be set or both be blank"))
            continue
        if not road:
            continue
        want = codes_for(marks, roads)
        if road not in want:
            expected = " or ".join(sorted(want)) or "no roads.csv road"
            found.append((where, f"roster_road {road!r} for marks {marks!r}: roads.csv gives {expected}"))
    return found


def main() -> int:
    try:
        with MASTER.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        roads = operations.read_roads(ROADS)
        found = problems(rows, roads)
    except (OSError, KeyError, operations.OpsDataError) as exc:
        print(f"FAIL     check_car_roads: a file it reads is missing or unreadable: {exc}")
        return 1
    failed = reported = 0
    for where, why in found:
        if where in REPORTED:
            print(f"REPORTED {where}: {why} ({REPORTED[where]})")
            reported += 1
        else:
            print(f"FAIL     {where}: {why}")
            failed += 1
    for rid in sorted(set(REPORTED) - {w for w, _ in found}):
        print(f"FAIL     {rid} is in REPORTED but is no longer a gap; remove it from check_car_roads.py")
        failed += 1
    print(f"check_car_roads: {len(rows)} rows; {failed} problem(s), {reported} reported")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
