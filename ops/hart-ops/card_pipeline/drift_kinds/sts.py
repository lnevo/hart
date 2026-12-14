"""make drift, STS: the STS masters and the car master against the STS snapshot (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from drift_kinds.core import Side, copy_path, rel

from car_live_sts import LiveCar, LiveStsError, compared_remarks, live_sts_diffs, sent_to_sts, sts_cars_want
from car_records import CarRow, QueueItem
from car_repo import read_queue, read_rows
from hartlib.root import use

use("ops/hart-ops/sts")
import sts_snapshot  # noqa: E402

STS_SNAPSHOT = sts_snapshot.SNAPSHOT_DIR
CAR_NOTE = (
    "compared with the car master directly, not through the STS seed: any master car may be in STS, and an STS car "
    "the master lacks is listed; a master car is missing only when car_queue.csv sends it to STS (a new car, or a "
    "row with no sts date: bin/cars publish sends those); remarks are compared as bin/cars publish writes them "
    "(<Type> <length>ft) for the STS cars whose remarks have that form; car code is not compared; location, load, "
    "status and destination are session state; STS remarks in another form, not compared: {other}"
)
Queue = Callable[[], list[QueueItem]]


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


def car_side(snapshot: Path, rows: list[CarRow], queue: Queue = read_queue) -> Side:
    path = snapshot / "cars.json"
    if not path.is_file():
        return not_compared("car", path, "cars.json is missing: make sts-snapshot writes it")
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(body, list):
            raise LiveStsError(f"{rel(path)} is not a list of cars")
        live = [LiveCar.from_api(car, rel(path)) for car in body]
    except (OSError, ValueError, LiveStsError) as err:
        return not_compared("car", path, f"cannot read {rel(path)}: {err}")
    seen: set[str] = set()
    duplicates = []
    for car in live:
        if car.reporting_marks in seen or not car.reporting_marks:
            duplicates.append(car.reporting_marks or "(no id)")
        seen.add(car.reporting_marks)
    seen.discard("")
    other = compared_remarks(live)[1]
    side = Side("car", "STS cars", rel(path), count=len(live), note=CAR_NOTE.format(other=" ".join(other) or "none"))
    side.duplicates = sorted(duplicates)
    side.missing = sorted(sent_to_sts(rows, queue()) - seen)
    side.extra = sorted(seen - sts_cars_want(rows).keys())
    side.mismatches = [d._asdict() for d in live_sts_diffs(rows, live)]
    return side


def sts_sides(
    snapshot: Path = STS_SNAPSHOT,
    masters: list[tuple[str, Path, str]] | None = None,
    car_rows: Callable[[], list[CarRow]] = lambda: read_rows()[0],
    queue: Queue = read_queue,
) -> list[Side]:
    snapshot = copy_path(snapshot)
    if not (snapshot / "meta.json").is_file():
        note = f"no {rel(snapshot / 'meta.json')}: run make sts-snapshot"
        kinds = ["loco", "car", *(side_kind(kind) for kind, _, _ in sts_snapshot.master_kinds())]
        return [not_compared(kind, snapshot, note) for kind in kinds]
    sides = [not_compared("loco", snapshot, "STS holds no locos")]
    sides.append(car_side(snapshot, car_rows(), queue))
    for kind, master, key in sts_snapshot.master_kinds() if masters is None else masters:
        sides.append(master_side(snapshot, kind, master, key))
    return sides
