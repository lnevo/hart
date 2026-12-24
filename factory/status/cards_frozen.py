"""The frozen report cards: scores.json and breakdowns.json, read only (D1224-86e7)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

KEPT = "docs/report-cards"
FORMAT = 1
LETTERS = ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-")
CUTOFFS: dict[int, tuple[float, ...]] = {10: (9.6, 9.3, 9.0, 8.7, 8.3, 8.0, 7.7, 7.3, 7.0, 6.7, 6.3, 6.0)}
CUTOFFS[4] = tuple(round(cut * 0.4, 2) for cut in CUTOFFS[10])
Reader = Callable[[str], str]


def letter(value: float, scale: int) -> str:
    # why: under the lowest cutoff is F
    for grade, cut in zip(LETTERS, CUTOFFS[scale], strict=False):
        if value >= cut - 1e-9:
            return grade
    return "F"


def detail(scores: Mapping[str, Any], ref: str, read: Reader) -> dict[str, Any]:
    # why: the portal's cards-detail.json; each card's last breakdown is kept in breakdowns.json, scored once and frozen
    try:
        kept = json.loads(read(f"{KEPT}/breakdowns.json"))
    except (OSError, ValueError):
        kept = {}
    cards: dict[str, Any] = {}
    for cat in scores.get("categories", []):
        points = cat.get("scores") or []
        latest = points[-1] if points else {}
        got = kept.get(cat["id"])
        cards[cat["id"]] = {
            "latest": {
                **{k: latest.get(k) for k in ("date", "value", "label", "provenance")},
                "wiki": cat.get("wiki"),
                "link": cat.get("link"),
            },
            "breakdown": got,
            "why": None if got else ("no score yet" if not latest else "scored by hand, with no kept measures"),
            "history": [{"date": s["date"], "value": s["value"], "label": s.get("label", "")} for s in points],
        }
    return {"format": FORMAT, "ref": ref, "cards": cards}
