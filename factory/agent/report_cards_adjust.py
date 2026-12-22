"""The trace every report card score point needs (R65): wiki/report-cards.md."""

from __future__ import annotations

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import hartlib.root  # why: on sys.path already; report_cards_v2.py, which imports this module, puts it there

ADJUST = "adjust"
RULE_DAY = "2026-12-14"
# why: R65 (owner D1214-b7ea): the points already in scores.json are kept as scored, with no rebaseline. The points
# why: with no v2 provenance on the rule's day (the v1 reviewer scores up to the v2 switch on 2026-12-08) are pinned
# why: in docs/report-cards/history-points.csv by card, date and value before any rescale (a rescale keeps the first value in scaled.from), each one
# why: once, so a point added later with an old date is not history; every other point is v2 or an adjustment
HISTORY_CSV = hartlib.root.REPO_ROOT / "docs/report-cards/history-points.csv"


def read_history(path: Path = HISTORY_CSV) -> dict[str, tuple[tuple[str, float], ...]]:
    out: dict[str, list[tuple[str, float]]] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["card"], []).append((row["date"], float(row["value"])))
    return {card: tuple(points) for card, points in out.items()}


class AdjustError(ValueError):
    pass


def last_scripted(points: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    # why: R65: an adjustment kept as history is a one-off, so record and the PR gate compare with the last scripted point
    for p in reversed(points):
        if p.get("method") != ADJUST:
            return p
    raise AdjustError("a card with adjustments only has no scripted point")


def scripted_high(points: Sequence[Mapping[str, Any]]) -> float:
    return max(float(p["value"]) for p in points if p.get("method") != ADJUST)


def history_left(
    history: Mapping[str, Sequence[tuple[str, float]]] | None = None,
) -> dict[str, list[tuple[str, float]]]:
    # why: read here, not at import: orient and the hooks import this module through report_cards_cadence, and a
    # why: code copy without docs/ (the housekeeping sweep's test repo) must still import it
    pinned = read_history() if history is None else history
    return {card: list(points) for card, points in pinned.items()}


@dataclass(frozen=True)
class Seen:
    card: str
    point: Mapping[str, Any]
    was: float
    earlier: Sequence[Mapping[str, Any]]


def untraced(seen: Seen, kept: Path, left: dict[str, list[tuple[str, float]]]) -> list[str]:
    # why: was is the value before any rescale; a v2 point is proved by report_cards_v2.verify from its kept files.
    # why: left is history_left() for the whole scores file: each pinned point passes once and is then used up
    method = seen.point.get("method")
    if method == "v2":
        return []
    if method == ADJUST:
        # why: R65 (D1221-e3ce): there is no hand adjustment; a point marked adjust is a hand-written one
        return [
            f"{seen.card} {seen.point.get('date')}: an adjustment; every point comes from report_cards_v2.py record (R65)"
        ]
    pinned = left.get(seen.card, [])
    key = next((k for k in pinned if k[0] == seen.point.get("date") and abs(k[1] - seen.was) < 1e-9), None)
    if key is not None:
        pinned.remove(key)
        return []
    return [
        f"{seen.card} {seen.point.get('date')}: no v2 provenance, no recorded adjustment and not one of the points "
        f"kept as history on {RULE_DAY}; a point comes from report_cards_v2.py record (R65)"
    ]
