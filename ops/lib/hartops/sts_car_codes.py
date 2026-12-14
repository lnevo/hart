"""The STS car code master sts_car_codes.csv and its reader (ADR-039; factory/data/sidecars.md)."""

from __future__ import annotations

import csv
from pathlib import Path

from hartlib.core.errors import HartlibError
from hartlib.root import REPO_ROOT

PATH = REPO_ROOT / "ops/hart-ops/data/sts_car_codes.csv"
KEY = "code"
NEEDED = (KEY, "description", "car_type")


class CarCodeError(HartlibError, ValueError):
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
        raise CarCodeError(f"cannot read the STS car codes {path}: {exc}") from exc
    missing = [c for c in NEEDED if c not in fields]
    if missing:
        raise CarCodeError(f"{path} has no {', '.join(missing)} column")
    out: dict[str, dict[str, str]] = {}
    lines: dict[str, int] = {}
    for line, row in enumerate(rows, start=2):
        if None in row:
            raise CarCodeError(f"{path}:{line}: more cells than the header")
        code = row[KEY] or ""
        if not code.strip() or code != code.strip():
            raise CarCodeError(f"{path}:{line}: {KEY} {code!r} is empty or has spaces around it")
        if code in out:
            raise CarCodeError(f"{path}:{line}: {KEY} {code} is already on line {lines[code]}")
        out[code] = {c: v or "" for c, v in row.items()}
        lines[code] = line
    return out


def car_types(path: Path = PATH) -> dict[str, str]:
    return {code: row["car_type"] for code, row in read(path).items() if row["car_type"]}
