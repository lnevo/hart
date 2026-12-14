"""make drift, the kinds in report order: a new kind is a module with a KIND and one line in KINDS (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

from drift_kinds import car, industry, loco, spot, train, waybill
from drift_kinds.core import Kind, Side
from drift_kinds.sts import sts_sides

KINDS: tuple[Kind, ...] = (
    loco.KIND,
    car.KIND,
    train.KIND,
    industry.KIND,
    spot.KIND,
    waybill.KIND,
)


def names() -> tuple[str, ...]:
    return tuple(kind.name for kind in KINDS)


def collect() -> list[Side]:
    return [side for kind in KINDS for side in kind.sides()] + sts_sides()
