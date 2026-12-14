"""The CC waybill label inventory master and its reader (ADR-039; factory/data/sidecars.md)."""

from __future__ import annotations

import csv
from pathlib import Path

from hartlib.core.errors import HartlibError
from hartlib.root import REPO_ROOT

PATH = REPO_ROOT / "ops/hart-ops/docs/print/waybills/HART_CC_Waybill_Inventory.csv"
KEY = "shipment_code"
NEEDED = (KEY, "on_hand_pairs")


class InventoryError(HartlibError, ValueError):
    pass


def path() -> Path:
    return PATH


def read_table(path: Path = PATH) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with Path(path).open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InventoryError(f"cannot read the waybill inventory {path}: {exc}") from exc
    missing = [c for c in NEEDED if c not in fields]
    if missing:
        raise InventoryError(f"{path} has no {' or '.join(missing)} column")
    seen: dict[str, int] = {}
    for line, row in enumerate(rows, start=2):
        if None in row:
            raise InventoryError(f"{path}:{line}: more cells than the header")
        code = row[KEY] or ""
        if not code.strip():
            raise InventoryError(f"{path}:{line}: {KEY} is empty")
        if code != code.strip():
            raise InventoryError(f"{path}:{line}: {KEY} {code!r} has spaces around it")
        if code in seen:
            raise InventoryError(f"{path}:{line}: {KEY} {code} is already on line {seen[code]}")
        seen[code] = line
    return fields, rows


def read(path: Path = PATH) -> dict[str, dict[str, str]]:
    return {row[KEY]: row for row in read_table(path)[1]}
