"""The waybill card master HART_Spot_Waybills.csv and its reader (ADR-039; factory/data/sidecars.md)."""

from __future__ import annotations

import csv
from pathlib import Path

from hartlib.core.errors import HartlibError
from hartlib.root import REPO_ROOT

PATH = REPO_ROOT / "ops/hart-ops/data/HART_Spot_Waybills.csv"
KEY = "card_id"
NEEDED = (
    KEY,
    "industry_id",
    "traffic",
    "industry",
    "card_kind",
    "usage",
    "spots",
    "flow",
    "commodity",
    "car_type",
    "route_from",
    "route_to",
    "via",
)


class SpotWaybillError(HartlibError, ValueError):
    pass


def path() -> Path:
    return PATH


def read(path: Path = PATH) -> dict[str, dict[str, str]]:
    try:
        with Path(path).open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise SpotWaybillError(f"cannot read the waybill master {path}: {exc}") from exc
    missing = [c for c in NEEDED if c not in fields]
    if missing:
        raise SpotWaybillError(f"{path} has no {', '.join(missing)} column")
    out: dict[str, dict[str, str]] = {}
    lines: dict[str, int] = {}
    for line, row in enumerate(rows, start=2):
        if None in row:
            raise SpotWaybillError(f"{path}:{line}: more cells than the header")
        card = row[KEY] or ""
        if not (card.isascii() and card.isdigit() and str(int(card)) == card):
            raise SpotWaybillError(f"{path}:{line}: {KEY} {card!r} is not a whole number")
        if card in out:
            raise SpotWaybillError(f"{path}:{line}: {KEY} {card} is already on line {lines[card]}")
        out[card] = {c: v or "" for c, v in row.items()}
        lines[card] = line
    return out
