"""make drift, trains: trains.csv against Operations Pro and the CATS train list (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

import csv
from pathlib import Path

from drift_kinds.core import Found, Kind, Side, compare, copy_path

from car_repo import HART_ROOT
from hartops import operations
from locos import cats_engine

TRAIN_MASTER = operations.TRAINS_CSV
OPS_TRAINS = operations.ROSTERS["trains"]
CATS_TRAINS = HART_ROOT / "cats/data/hart_trains.csv"
OPS_TRAIN_FIELDS = {"engine road": "engineRoad", "engine model": "engineModel"}
CATS_TRAIN_FIELDS = {c: c for c in ("train_name", "engine", "font", "runs_job", "notes")}


def keyed(rows: list[dict[str, str]], key: str, by_name: dict[str, str] | None = None) -> Found:
    out: dict[str, dict[str, str]] = {}
    duplicates = []
    for row in rows:
        name = (row.get(key) or "").strip()
        name = (by_name or {}).get(name, name)
        if name in out or not name:
            duplicates.append(name or f"(no {key})")
        out.setdefault(name, row)
    out.pop("", None)
    return out, sorted(duplicates)


def ops_trains(path: Path, by_name: dict[str, str]) -> Found | None:
    if not path.is_file():
        return None
    return keyed([dict(e.attrib) for e in operations.trains(path)], "name", by_name)


def cats_rows(path: Path) -> Found | None:
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8") as fh:
        return keyed(list(csv.DictReader(fh)), "train_symbol")


def train_sides(
    master: Path = TRAIN_MASTER,
    locos_csv: Path = operations.LOCOS_CSV,
    ops: Path = OPS_TRAINS,
    cats: Path = CATS_TRAINS,
) -> list[Side]:
    ops, cats = copy_path(ops), copy_path(cats)
    trains = operations.read_trains(master, need=("engine", "font", "runs_job", "opspro_name", "opspro"))
    locos = operations.read_locos(locos_csv)
    # why: an Operations Pro train is named by the master's opspro_name, else by its train_symbol
    by_name = {t.opspro_name or t.symbol: t.symbol for t in trains.values()}
    found = ops_trains(ops, by_name)
    ops_rows = found[0] if found else {}
    engines = {}
    for symbol, t in trains.items():
        if t.opspro != "yes":  # why: opspro no, the train runs on the CATS desks only (R23A, R23P, OCS1)
            continue
        loco = locos.get(t.engine)
        # why: the owner's rule: any train with a blank Operations Pro engineRoad takes its power on the day (CK1)
        assigned = symbol in ops_rows and not ops_rows[symbol].get("engineRoad", "").strip()
        engines[symbol] = {"engineRoad": loco.road_name, "engineModel": loco.model} if loco and not assigned else {}
    ops_side = compare("train", "Operations Pro trains", ops, engines, found, OPS_TRAIN_FIELDS)
    # why: the rows cats/scripts/build_hart_trains.py writes, so the built copy is checked against its builder
    built = {
        s: {
            "train_name": t.name,
            "engine": cats_engine(t.engine),
            "font": t.font,
            "runs_job": t.runs_job,
            "notes": t.notes,
        }
        for s, t in trains.items()
        if t.on_desks
    }
    # why: the builder writes every column from the master, so a blank in the master is a value the copy must match
    cats_side = compare(
        "train", "CATS train list (built)", cats, built, cats_rows(cats), CATS_TRAIN_FIELDS, blank_is_value=True
    )
    return [ops_side, cats_side]


KIND = Kind("train", train_sides)
