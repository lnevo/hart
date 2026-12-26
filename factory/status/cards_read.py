"""The portal's report cards: the old scores, then the nightly results (wiki/projects/rerail.md, W8b)."""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

KEPT = "docs/report-cards"
NIGHTLY = "nightly.jsonl"  # why: factory/agent/report_cards_nightly.py writes it, outside git
LATE_DAYS = 2
FORMAT = 1
LETTERS = ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-")
CUTOFFS: dict[int, tuple[float, ...]] = {10: (9.6, 9.3, 9.0, 8.7, 8.3, 8.0, 7.7, 7.3, 7.0, 6.7, 6.3, 6.0)}
CUTOFFS[4] = tuple(round(cut * 0.4, 2) for cut in CUTOFFS[10])
# why: the lean counts and their names on the page; a missing count is still listed, as not measured
LEAN = {
    "factory_lines_per_railroad_line": "Factory lines per railroad line",
    "factory_lines": "Factory lines",
    "railroad_lines": "Railroad lines",
    "test_lines_per_code_line": "Test lines per code line",
    "factory_test_lines": "Factory test lines",
    "ci_minutes_7_days": "CI minutes, last 7 days",
    "median_hours_to_merge": "Median hours to merge",
    "factory_only_merge_share": "Factory-only merge share",
}
Reader = Callable[[str], str]
Lines = Sequence[Mapping[str, Any]]


def letter(value: float, scale: int) -> str:
    # why: under the lowest cutoff is F
    for grade, cut in zip(LETTERS, CUTOFFS[scale], strict=False):
        if value >= cut - 1e-9:
            return grade
    return "F"


def number(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def cache_folder() -> Path:
    return Path(os.environ.get("HART_REPORT_CARDS_CACHE") or Path.home() / ".cache/hart/report-cards")


def usable(line: Any) -> bool:
    if not isinstance(line, dict) or not isinstance(line.get("cards"), dict):
        return False
    try:
        date.fromisoformat(line["date"])
    except (KeyError, TypeError, ValueError):
        return False
    return all(
        isinstance(c, dict)
        and isinstance(c.get("label"), str)
        and isinstance(c.get("measures"), dict)
        and isinstance(c.get("breakdown"), dict)
        and isinstance(c["breakdown"].get("areas"), list)
        and (c.get("value") is None or number(c.get("value")))
        for c in line["cards"].values()
    )


def nightly_lines(folder: Path | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    path = (folder or cache_folder()) / NIGHTLY
    try:
        texts = path.read_bytes().decode("utf-8", "replace").split("\n")
    except OSError as e:
        return [], [f"report cards: no nightly results read, {NIGHTLY}: {type(e).__name__}"]
    lines, warnings = [], []
    for n, text in enumerate(texts, 1):
        if not text.strip():
            continue
        try:
            line = json.loads(text)
        except (ValueError, RecursionError):
            line = None
        if usable(line):
            lines.append(line)
        else:
            warnings.append(f"report cards: {NIGHTLY} line {n} left out: not a nightly result")
    return sorted(lines, key=lambda x: x["date"]), warnings


def results(lines: Lines, card: str) -> list[tuple[str, Mapping[str, Any]]]:
    by_day = {x["date"]: x["cards"][card] for x in lines if card in x["cards"]}
    return sorted(by_day.items())


def late(day: str, today: date) -> bool:
    return (today - date.fromisoformat(day)).days > LATE_DAYS


def words(key: str) -> str:
    return key.replace("_", " ").capitalize().replace("Ci ", "CI ").replace("Codeql", "CodeQL")


def shown(key: str, value: Any) -> str | None:
    # why: None is what the pages print as "not measured"; a missing measure is never 0
    if not number(value):
        return None
    return f"{value * 100:.1f}%" if key.endswith("_share") else f"{round(value, 3):g}"


def breakdown(day: str, got: Mapping[str, Any]) -> dict[str, Any] | None:
    areas = []
    for a in got["breakdown"]["areas"]:
        parts, missing = a.get("parts") or {}, a.get("not_measured") or []
        score = a.get("score")
        areas.append(
            {
                "area": a.get("area", ""),
                "score": score,
                "grade": letter(score, 10) if number(score) else None,
                "measures": [
                    {"name": words(k), "shown": shown(k, got["measures"].get(k)), "points": parts.get(k)}
                    for k in [*parts, *missing]
                ],
            }
        )
    if not areas:
        return None
    incomplete = [a["area"] for a in got["breakdown"]["areas"] if a.get("not_measured")]
    return {"date": day, "areas": areas, "incomplete": incomplete}


def area_table(got: Mapping[str, Any]) -> dict[str, Any]:
    rows = [
        [a["area"], round(a["score"], 2), a["grade"]] if a["grade"] else [a["area"], "not measured", ""]
        for a in got["areas"]
    ]
    return {"columns": ["Area", "Score", "Grade"], "rows": rows}


def counts(lines: Lines, today: date) -> list[dict[str, Any]]:
    got = results(lines, "lean")
    if not got:
        return []
    day, card = got[-1]
    keys = [*LEAN, *(k for k in card["measures"] if k not in LEAN)]
    rows = [{"name": LEAN.get(k, words(k)), "shown": shown(k, card["measures"].get(k))} for k in keys]
    return [{"id": "lean", "title": "Lean factory", "date": day, "late": late(day, today), "rows": rows}]


def join(scores: Mapping[str, Any], lines: Lines, today: date) -> dict[str, Any]:
    # why: a point's `line` is what it compares with, a nightly label or an old point's scoring method
    data = copy.deepcopy(dict(scores))
    for cat in data.get("categories", []):
        points = [{**p, "line": p.get("method", "")} for p in cat.get("scores") or []]
        got = results(lines, cat["id"])
        points += [
            {"date": day, "value": c["value"], "label": c["label"], "line": c["label"], "nightly": True}
            for day, c in got
            if c["value"] is not None
        ]
        cat["scores"] = sorted(points, key=lambda p: p.get("date", ""))
        if not cat["scores"]:
            continue
        last = cat["scores"][-1]
        nightly = bool(last.get("nightly"))
        mark = "old" if not nightly else "late" if late(last["date"], today) else ""
        cat["current"] = {
            "value": last.get("value"),
            "date": last.get("date", ""),
            "measured": nightly,
            "line": last["line"],
            "mark": mark,
        }
        if got and got[-1][1]["value"] is None:
            cat["current"]["unscored"] = got[-1][0]
        # why: the old area table and card text are about the old scoring
        newest = breakdown(*got[-1]) if nightly and got else None
        if newest:
            cat["table"] = area_table(newest)
            if cat["id"] != "code":  # why: the code card's text still says what its one area is
                names = ", ".join(a["area"] for a in newest["areas"])
                cat["what"] = f"Scored nightly by script: the mean of its areas ({names})."
    data["counts"] = counts(lines, today)
    return data


def detail(scores: Mapping[str, Any], lines: Lines, ref: str, read: Reader) -> dict[str, Any]:
    # why: the portal's cards-detail.json: each card's newest nightly breakdown, or the one kept in git
    try:
        kept = json.loads(read(f"{KEPT}/breakdowns.json"))
    except (OSError, ValueError):
        kept = {}
    cards: dict[str, Any] = {}
    for cat in scores.get("categories", []):
        points = cat.get("scores") or []
        latest = points[-1] if points else {}
        newer = results(lines, cat["id"])
        got = breakdown(*newer[-1]) if newer else kept.get(cat["id"])
        why = None
        if not got:
            why = "no score yet" if not latest else "scored by hand, with no kept measures"
            if newer:
                why = f"the nightly run of {newer[-1][0]} measured no area"
        cards[cat["id"]] = {
            "latest": {
                **{k: latest.get(k) for k in ("date", "value", "label", "provenance")},
                "wiki": cat.get("wiki"),
                "link": cat.get("link"),
            },
            "breakdown": got,
            "why": why,
            "history": [{"date": s["date"], "value": s["value"], "label": s.get("label", "")} for s in points],
        }
    return {"format": FORMAT, "ref": ref, "cards": cards}
