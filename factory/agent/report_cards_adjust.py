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


# why: from and the base point's value are both rounded to 3 places, and a later rescale rounds each once more
SCALE_ROUNDING = 0.0011
# why: R65: the code card is the grader's grade point with nothing added or taken off, so it has no adjustment
NO_ADJUST = ("code",)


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
        return adjustment_problems(seen, kept)
    pinned = left.get(seen.card, [])
    key = next((k for k in pinned if k[0] == seen.point.get("date") and abs(k[1] - seen.was) < 1e-9), None)
    if key is not None:
        pinned.remove(key)
        return []
    return [
        f"{seen.card} {seen.point.get('date')}: no v2 provenance, no recorded adjustment and not one of the points "
        f"kept as history on {RULE_DAY}; a point comes from report_cards_v2.py record (R65)"
    ]


def adjustment_problems(seen: Seen, kept: Path) -> list[str]:
    card, point, was = seen.card, seen.point, seen.was
    where = f"{card} {point.get('date')}"
    if card in NO_ADJUST:
        return [f"{where}: an adjustment on the code card (R65 takes the grader's number as measured)"]
    adj = point.get("adjusted")
    if not isinstance(adj, Mapping):
        return [f"{where}: method adjust with no adjusted record"]
    try:
        start, step = float(adj["from"]), float(adj["by"])
        base = adj["base"]
        prov = dict(base["provenance"])
    except (KeyError, TypeError, ValueError) as err:
        return [f"{where}: an adjustment needs from, by and the base point it adjusts: {err}"]
    problems = []
    if not str(adj.get("reason") or "").strip():
        problems.append(f"{where}: an adjustment with no reason")
    if round(start + step, 3) != round(was, 3):
        problems.append(f"{where}: stored {was}, adjusted from {start} by {step} gives {round(start + step, 3)}")
    if adj.get("rubric") != prov.get("rubric"):
        problems.append(
            f"{where}: adjusted under rubric {adj.get('rubric')}, its base point names {prov.get('rubric')}"
        )
    elif not (kept / "rubrics" / f"{adj.get('rubric')}.toml").is_file():
        problems.append(f"{where}: adjusted under rubric {adj.get('rubric')}, which is not kept")
    return problems + base_problems(seen, base, prov, start)


def base_problems(seen: Seen, base: Mapping[str, Any], prov: Mapping[str, Any], start: float) -> list[str]:
    # why: review of R65: the base is the card's last scripted point before the adjustment, and from is its value then
    where = f"{seen.card} {seen.point.get('date')}"
    try:
        last = last_scripted(seen.earlier)
    except AdjustError:
        last = {}
    if not (last.get("method") == "v2" and last.get("date") == base.get("date") and last.get("provenance") == prov):
        return [f"{where}: its base ({base.get('date')}, {prov}) is not the card's last scripted point before it"]
    # why: a rescale after the adjustment scaled the base and the adjustment by the same factor
    factor = float((seen.point.get("scaled") or {}).get("factor", 1.0))
    if abs(start * factor - float(last["value"])) > SCALE_ROUNDING:
        return [f"{where}: adjusted from {start}, its base point holds {last['value']}"]
    return []
