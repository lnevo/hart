"""One-off report card adjustments and the trace every score point needs (R65): wiki/report-cards.md."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ADJUST = "adjust"
RULE_DAY = "2026-12-14"
# why: R65 (owner D1214-b7ea): the points already in scores.json are kept as scored, with no rebaseline. The points
# why: with no v2 provenance on the rule's day (the v1 reviewer scores up to the v2 switch on 2026-12-08) are pinned
# why: here by card, date and value before any rescale (a rescale keeps the first value in scaled.from), each one
# why: once, so a point added later with an old date is not history; every other point is v2 or an adjustment
HISTORY: dict[str, tuple[tuple[str, float], ...]] = {
    "project": (("2026-10-31", 7.5), ("2026-10-31", 8.0), ("2026-11-22", 8.5), ("2026-11-27", 9.0),
                ("2026-12-07", 9.167), ("2026-12-08", 9.217)),
    "code": (("2026-11-26", 7.04), ("2026-11-26", 7.56), ("2026-11-26", 7.8), ("2026-11-26", 7.96),
             ("2026-11-27", 8.04), ("2026-11-27", 8.2), ("2026-11-27", 8.34), ("2026-11-27", 8.37),
             ("2026-11-27", 8.37), ("2026-12-07", 8.73), ("2026-12-08", 9.41), ("2026-12-08", 9.5)),
    "data": (("2026-11-25", 4.0), ("2026-11-27", 8.0), ("2026-12-07", 8.5), ("2026-12-08", 8.714),
             ("2026-12-08", 9.143)),
    "ux": (("2026-11-28", 6.813), ("2026-11-28", 7.25), ("2026-11-28", 7.611), ("2026-11-28", 7.833),
           ("2026-12-07", 8.0), ("2026-12-07", 9.444), ("2026-12-07", 9.556)),
    "ax": (("2026-11-25", 6.1), ("2026-11-25", 7.0), ("2026-11-27", 8.5), ("2026-11-28", 8.8),
           ("2026-12-07", 8.9), ("2026-12-08", 9.0)),
}  # fmt: skip
# why: from and the base point's value are both rounded to 3 places, and a later rescale rounds each once more
SCALE_ROUNDING = 0.0011
# why: R57: the code card is the grader's grade point with nothing added or taken off, so it takes no adjustment
NO_ADJUST = ("code",)
PROVENANCE = ("commit", "measures", "rubric")


class AdjustError(ValueError):
    pass


@dataclass(frozen=True)
class Ask:
    card: str
    reason: str
    label: str
    today: date
    to: float | None = None
    by: float | None = None


def last_scripted(points: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    # why: R65: an adjustment is a one-off, so record, rescale, the cadence hold and the PR gate compare with this
    for p in reversed(points):
        if p.get("method") != ADJUST:
            return p
    raise AdjustError("a card with adjustments only has no scripted point")


def scripted_high(points: Sequence[Mapping[str, Any]]) -> float:
    return max(float(p["value"]) for p in points if p.get("method") != ADJUST)


def adjustment(points: Sequence[Mapping[str, Any]], ask: Ask) -> dict[str, Any]:
    if ask.card in NO_ADJUST:
        raise AdjustError(f"{ask.card}: the code card is the grader's number with nothing added or taken off (R57)")
    if not ask.reason.strip():
        raise AdjustError("an adjustment needs --reason")
    if (ask.to is None) == (ask.by is None):
        raise AdjustError("give --to or --by, not both")
    base = last_scripted(points)
    prov = base.get("provenance") or {}
    if base.get("method") != "v2" or not all(prov.get(k) for k in PROVENANCE):
        raise AdjustError(f"{ask.card}: its last scripted point ({base.get('date')}) has no v2 provenance to adjust")
    was = float(base["value"])
    value = round(ask.to if ask.to is not None else was + float(ask.by or 0.0), 3)
    if not 0.0 <= value <= 10.0:
        raise AdjustError(f"{ask.card}: {value} is not on the 0 to 10 scale")
    if value == round(was, 3):
        raise AdjustError(f"{ask.card}: {value} is its last scripted value; nothing to adjust")
    return {
        "date": ask.today.isoformat(),
        "value": value,
        "label": ask.label,
        "method": ADJUST,
        "adjusted": {
            "from": was,
            "by": round(value - was, 3),
            "reason": ask.reason.strip(),
            "rubric": prov["rubric"],
            "base": {"date": base["date"], "provenance": {k: prov[k] for k in PROVENANCE}},
        },
    }


def history_left(
    history: Mapping[str, Sequence[tuple[str, float]]] = HISTORY,
) -> dict[str, list[tuple[str, float]]]:
    return {card: list(points) for card, points in history.items()}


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
        f"kept as history on {RULE_DAY}; a point comes from report_cards_v2.py record, rescale or adjust (R65)"
    ]


def adjustment_problems(seen: Seen, kept: Path) -> list[str]:
    card, point, was = seen.card, seen.point, seen.was
    where = f"{card} {point.get('date')}"
    if card in NO_ADJUST:
        return [f"{where}: an adjustment on the code card (R57 takes the grader's number as measured)"]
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
