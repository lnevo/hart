"""make drift, STS: the STS masters and the car master against the STS snapshot (docs/data/drift.md)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from drift_kinds.core import Side, compare, copy_path, rel

from car_fields import seed_helpers
from car_live_sts import LiveCar, LiveStsError, sts_cars_want
from car_paths import FINAL_DIR
from car_records import CarRow
from car_repo import MERGED, METADATA, read_queue, read_rows, row_id
from hartlib.root import use

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402

STS_SNAPSHOT = sts_snapshot.SNAPSHOT_DIR
CAR_NOTE = (
    "compared: reporting marks (road and number) and remarks (type and length, as the seed writes them); "
    "car code is not compared (the seed derives it from type, class and its config); "
    "location, load, status and destination are session state"
)
READY_NOTE = (
    "; a master car is expected in STS only when the seed or bin/cars publish sends it: a photo in CarImagesFinal "
    "(generate_hart_seed.roster_ids_with_final_images), a row of sts_added_cars.csv, or a car_queue.csv row not yet "
    "sent; {n} master cars are not ready for STS and are left out"
)
PassengerTypes = Callable[[], tuple[frozenset[str] | None, str]]
ReadyIds = Callable[[], tuple[frozenset[str] | None, str]]


def seed_passenger_types() -> tuple[frozenset[str] | None, str]:
    gen, why = seed_helpers()
    return (None, why or "") if gen is None else (frozenset(gen.PASSENGER_TYPES), "")


def seed_ready_ids() -> tuple[frozenset[str] | None, str]:
    """The roster ids that go to STS (owner, 2026-12-08: cars not ready for STS stay out of it).

    The seed's add_cars takes a freight car whose image_metadata.csv row names a CarImagesFinal photo that exists,
    and the cars of sts_added_cars.csv; bin/cars publish sends the car_queue.csv rows with no sts date through
    add_hart_cars.py, which adds them to sts_added_cars.csv.
    """
    gen, why = seed_helpers()
    if gen is None:
        return None, why or ""
    if not FINAL_DIR.is_dir():
        return None, f"{rel(FINAL_DIR)} is missing: the seed sends only the cars with a photo there"
    photos = gen.roster_ids_with_final_images(METADATA, FINAL_DIR, MERGED)
    added = gen.load_added_cars(MERGED.parent)
    queued = {q["roster_id"] for q in read_queue() if not q["sts"]}
    return frozenset(photos | set(added) | queued), ""


def not_compared(kind: str, path: Path, note: str) -> Side:
    return Side(kind, "STS snapshot", rel(path), compared=False, note=note)


def side_kind(kind: str) -> str:
    return f"STS {kind.removesuffix('s')}"


def master_side(snapshot: Path, kind: str, master: Path, key: str) -> Side:
    name = side_kind(kind)
    path = snapshot / f"{kind}.json"
    try:
        rows = sts_snapshot.read_snapshot_kind(snapshot, kind)
        found = sts_snapshot.compare_kind(kind, master, rows, key)
    except sts_snapshot.SnapshotError as err:
        return not_compared(name, path, str(err))
    if found.missing_master:
        return not_compared(name, path, f"no master yet ({rel(master)} does not exist)")
    side = Side(name, "STS snapshot", rel(path), count=len(rows))
    seen: set[str] = set()
    for row in rows:
        value = str(row.get(key) or "")
        if value in seen or not value:
            side.duplicates.append(value or "(no id)")
        seen.add(value)
    side.duplicates.sort()
    side.missing = list(found.only_master)
    side.extra = [value for value in found.only_sts if value]
    side.mismatches = [{"car_id": c, "field": f, "repo": want, "tool": got} for c, f, want, got in found.diffs]
    side.note = f"master {rel(master)}" + (
        f"; not compared (no such field in the snapshot): {', '.join(found.not_compared)}" if found.not_compared else ""
    )
    return side


def car_side(
    snapshot: Path,
    rows: list[CarRow],
    passenger_types: PassengerTypes = seed_passenger_types,
    ready_ids: ReadyIds = seed_ready_ids,
) -> Side:
    path = snapshot / "cars.json"
    if not path.is_file():
        return not_compared("car", path, "cars.json is missing: make sts-snapshot writes it")
    passengers, why = passenger_types()
    if passengers is None:
        return not_compared("car", path, f"cannot load the sts-helpers seed for its passenger types: {why}")
    ready, why = ready_ids()
    if ready is None:
        return not_compared("car", path, f"cannot tell which master cars go to STS: {why}")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(body, list):
            raise LiveStsError(f"{rel(path)} is not a list of cars")
        live = [LiveCar.from_api(car, rel(path)) for car in body]
    except (OSError, ValueError, LiveStsError) as err:
        return not_compared("car", path, f"cannot read {rel(path)}: {err}")
    tool: dict[str, dict[str, str]] = {}
    duplicates = []
    for car in live:
        if car.reporting_marks in tool or not car.reporting_marks:
            duplicates.append(car.reporting_marks or "(no id)")
        tool.setdefault(car.reporting_marks, {"remarks": car.remarks})
    tool.pop("", None)
    want = sts_cars_want([r for r in rows if row_id(r) in ready], passengers)
    side = compare("car", "STS cars", path, want, (tool, sorted(duplicates)), {"remarks": "remarks"})
    side.note = CAR_NOTE + READY_NOTE.format(n=len(sts_cars_want(rows, passengers)) - len(want))
    return side


def sts_sides(
    snapshot: Path = STS_SNAPSHOT,
    masters: list[tuple[str, Path, str]] | None = None,
    car_rows: Callable[[], list[CarRow]] = lambda: read_rows()[0],
    passenger_types: PassengerTypes = seed_passenger_types,
    ready_ids: ReadyIds = seed_ready_ids,
) -> list[Side]:
    snapshot = copy_path(snapshot)
    if not (snapshot / "meta.json").is_file():
        note = f"no {rel(snapshot / 'meta.json')}: run make sts-snapshot"
        kinds = ["loco", "car", *(side_kind(kind) for kind, _, _ in sts_snapshot.master_kinds())]
        return [not_compared(kind, snapshot, note) for kind in kinds]
    sides = [not_compared("loco", snapshot, "STS holds no locos")]
    sides.append(car_side(snapshot, car_rows(), passenger_types, ready_ids))
    for kind, master, key in sts_snapshot.master_kinds() if masters is None else masters:
        sides.append(master_side(snapshot, kind, master, key))
    return sides
