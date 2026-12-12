#!/usr/bin/env hart-python
"""Check the public rolling-stock gallery against the car and loco masters (ADR-039, lane L6), and the car roads.

``www/data/fleet-gallery.json`` is a copy (``bin/cars site --apply`` adds each photographed car or loco; the Photos
page reads it). The masters are ``image_metadata.csv`` (cars, ADR-013) and ``locos.csv``. It fails when: an item names
no master row (by ``source_image`` stem, else ``roster_id``); an item's ``number`` or ``type`` is not its row's
(``Locomotive`` for a loco only the loco master has); ``Locomotive`` items are not exactly the ``locos`` album, or one
type spans albums; an album ``count`` is wrong or an item id repeats; a row with a ``source_image`` is missing, unless
its text holds the private name. Captions and road names are the card's wording and are not compared. It also holds
each car's ``roster_road`` to roads.csv (road_problems). It writes nothing.

    python3 www/scripts/check_fleet_gallery.py
"""

from __future__ import annotations

import dataclasses
import json
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartlib.core import paths  # noqa: E402
from hartops import operations  # noqa: E402

ROOT = paths.REPO_ROOT
hartlib.root.use("ops/hart-ops/card_pipeline")
from private_name import contains_private_name  # noqa: E402  (the rule bin/cars site applies)

GALLERY = ROOT / "www/data/fleet-gallery.json"
CARS, LOCOS, ROADS = operations.CARS_CSV, operations.LOCOS_CSV, operations.ROADS_CSV
# roster_id -> a car road the owner has yet to settle (data review R6): printed, not failed; a settled one fails.
ROAD_GAPS: dict[str, str] = {}
LOCO_TYPE = "Locomotive"
LOCO_ALBUM = "locos"


def stem(name: str) -> str:
    return Path(name).stem if name else ""


def _private(row: dict) -> bool:
    return bool(contains_private_name(" ".join(str(v) for v in row.values())))


def check(gallery: dict, cars: list[dict], locos: list[dict]) -> list[str]:
    problems: list[str] = []
    for name, rows in (("car", cars), ("loco", locos)):
        for photo, n in sorted(Counter(stem(r["source_image"]) for r in rows if r.get("source_image")).items()):
            if n > 1:
                problems.append(f"{n} {name} rows share the photo {photo!r}; each photo is one row")
    car_by_photo, loco_by_photo = (
        {stem(r["source_image"]): r for r in rows if r.get("source_image")} for rows in (cars, locos)
    )
    car_by_id, loco_by_id = ({r["roster_id"]: r for r in rows if r.get("roster_id")} for rows in (cars, locos))
    items = gallery.get("items", [])
    shown: set[str] = set()
    type_albums: dict[str, set[str]] = {}
    for item in items:
        label = item.get("id") or item.get("title") or "?"
        photo = stem(item.get("src", ""))
        car, loco = car_by_photo.get(photo), loco_by_photo.get(photo)
        if car is None and loco is None and item.get("roster_id"):
            car, loco = car_by_id.get(item["roster_id"]), loco_by_id.get(item["roster_id"])
            if car is None and loco is None:
                problems.append(f"item {label}: roster_id {item['roster_id']!r} is in neither master")
                continue
        elif car is None and loco is None:
            problems.append(
                f"item {label}: its photo {photo!r} is no master row's source_image, and it names no roster_id"
            )
            continue
        else:
            shown.add(photo)
            rids = {r["roster_id"] for r in (car, loco) if r and r.get("roster_id")}
            if item.get("roster_id") and item["roster_id"] not in rids:
                problems.append(
                    f"item {label}: roster_id {item['roster_id']!r}; its photo's row has "
                    f"{' or '.join(sorted(rids)) or 'none'}"
                )
        numbers = {r["road_number"] for r in (car, loco) if r}
        if item.get("number") and item["number"] not in numbers:
            problems.append(f"item {label}: number {item['number']!r}; the master has {' or '.join(sorted(numbers))}")
        want_type = car["car_type"] if car else LOCO_TYPE
        if item.get("type") != want_type:
            problems.append(f"item {label}: type {item.get('type')!r}; the master has {want_type!r}")
        if (item.get("type") == LOCO_TYPE) != (item.get("album") == LOCO_ALBUM):
            problems.append(
                f"item {label}: type {item.get('type')!r} in album {item.get('album')!r}; "
                f"{LOCO_TYPE} goes in {LOCO_ALBUM!r} and nothing else does"
            )
        type_albums.setdefault(item.get("type", ""), set()).add(item.get("album", ""))
    for kind, albums in sorted(type_albums.items()):
        if len(albums) > 1:
            problems.append(f"type {kind!r} is in several albums: {', '.join(sorted(albums))}")
    counts = Counter(i.get("album") for i in items)
    album_ids = {album.get("id") for album in gallery.get("albums", [])}
    for album in gallery.get("albums", []):
        if album.get("count") != counts.get(album.get("id"), 0):
            problems.append(
                f"album {album.get('id')!r} count is {album.get('count')}; it has {counts.get(album.get('id'), 0)} items"
            )
    for album in sorted(set(counts) - album_ids, key=str):
        problems.append(f"album {album!r} has items but is not in albums")
    for item_id, n in sorted(Counter(i.get("id") for i in items).items(), key=lambda kv: str(kv[0])):
        if n > 1:
            problems.append(f"id {item_id!r} is given to {n} items")
    for name, by_photo in (("car", car_by_photo), ("loco", loco_by_photo)):
        for photo, row in sorted(by_photo.items()):
            if photo not in shown and not _private(row):
                problems.append(
                    f"{name} row {row.get('roster_id') or photo} ({row['source_image']}) has a photo but no "
                    f"gallery item (bin/cars site --apply adds it)"
                )
    return problems


def road_problems(cars: list[operations.Car], roads: operations.Roads) -> list[str]:
    """Ruling 15 of the data review: a roster car's roster_road is roads.csv's road for its painted reporting_marks
    (hartops.operations.road_mismatches; read_cars stops on a roster_id on two rows or without its roster_road)."""
    off = {c.roster_id: c for c in operations.road_mismatches(cars, roads)}
    problems = [
        f"car master row {rid}: roster_road {c.roster_road!r} for marks {c.reporting_marks!r}; roads.csv: "
        f"{operations.marks_road(roads, c.reporting_marks) or '-'}"
        for rid, c in off.items()
        if rid not in ROAD_GAPS
    ]
    return problems + [f"ROAD_GAPS: {rid} is settled; remove it" for rid in sorted(set(ROAD_GAPS) - set(off))]


def main() -> int:
    gallery = json.loads(GALLERY.read_text(encoding="utf-8"))
    try:  # each reader stops on a row out of shape: one line, no traceback
        cars, roads = operations.read_cars(CARS), operations.read_roads(ROADS)
        locos = [dataclasses.asdict(r) for r in operations.read_locos(LOCOS).values()]
    except operations.OpsDataError as exc:
        print(f"FAIL     check_fleet_gallery: {exc}")
        return 1
    problems = check(gallery, operations.read_car_rows(CARS, check=False), locos) + road_problems(cars, roads)
    for rid, why in ROAD_GAPS.items():
        print(f"check_fleet_gallery: reported: car {rid}: {why} (an owner question)")
    for p in problems:
        print(f"check_fleet_gallery: {p}", file=sys.stderr)
    if problems:
        print(
            f"check_fleet_gallery: {len(problems)} difference(s) between {GALLERY.relative_to(ROOT)} and the masters",
            file=sys.stderr,
        )
        return 1
    albums = ", ".join(f"{a['id']} {a['count']}" for a in gallery.get("albums", []))
    print(f"check_fleet_gallery: ok ({len(gallery.get('items', []))} items: {albums})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
