"""make drift, STS: the snapshot holds no cars or locos yet, so each is listed as not compared (docs/data/drift.md)."""

from __future__ import annotations

from pathlib import Path

from drift_kinds.core import Side, rel

from hartlib import operations

STS_SNAPSHOT = operations.HART_OPS_DATA / "sts_snapshot"
STS_KINDS = ("loco", "car")


def sts_sides(snapshot: Path = STS_SNAPSHOT) -> list[Side]:
    files = sorted(p.stem for p in snapshot.glob("*.json")) if snapshot.is_dir() else []
    note = "the snapshot holds no cars or locos (" + (", ".join(files) or "no snapshot") + ")"
    return [Side(kind, "STS", rel(snapshot), compared=False, note=note) for kind in STS_KINDS]
