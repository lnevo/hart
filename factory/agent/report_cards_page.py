#!/usr/bin/env hart-python
"""Check the report-card scores master and print slippage.

    report_cards_page.py check
    report_cards_page.py slippage

`check` validates docs/report-cards/scores.json. `slippage` prints each category's latest score
against the one before it and exits 1 when any category went down.

Every card is on the 10-point scale with the school percent cutoffs (A+ 9.6, A 9.3, A- 9.0 ...); a file's grade
point takes them as a share of 4 (A+ 3.84, A 3.72 ...). Under the lowest cutoff is F. LETTERS and CUTOFFS are the one copy:
the status portal's build (factory/status/build.py) puts them into its cards.json.

`dashboards` in the master keeps the claude.ai wave dashboards from before 2026-11-30 (the status portal
rebuilds them from their saved copies, factory/status/history.py); `check` still validates those entries.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SCORES = REPO / "docs/report-cards/scores.json"
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT([01]\d|2[0-3]):[0-5]\d$")
CATEGORY_KEYS = {"id", "title", "scale", "what", "wiki", "scores"}
DASHBOARD_KEYS = {"id", "title", "start", "store", "link", "wiki", "summary"}
BUILD_KEYS = DASHBOARD_KEYS - {"store"} | {"end"}
LETTERS = ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-")
CUTOFFS: dict[int, tuple[float, ...]] = {10: (9.6, 9.3, 9.0, 8.7, 8.3, 8.0, 7.7, 7.3, 7.0, 6.7, 6.3, 6.0)}
CUTOFFS[4] = tuple(round(cut * 0.4, 2) for cut in CUTOFFS[10])


class CardsError(Exception):
    """The scores master or a store copy is refused; the message names the record and the reason."""


def letter(value: float, scale: int) -> str:
    """The letter grade, with + or -, of a score on a 4-point or 10-point scale."""
    for grade, cut in zip(LETTERS, CUTOFFS[scale]):
        if value >= cut - 1e-9:
            return grade
    return "F"


def cutoff(value: float, scale: int) -> float:
    return next((cut for cut in CUTOFFS[scale] if value >= cut - 1e-9), 0.0)


def load_scores(path: Path = SCORES) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise CardsError(f"{path}: {exc}") from exc
    validate(data)
    return data


def validate(data: dict[str, Any]) -> None:
    """Refuse a master the page cannot draw: missing keys, bad dates, duplicate ids, scores off scale."""
    seen: set[str] = set()
    for cat in data.get("categories", []):
        check_category(cat, seen)
    for item in data.get("unscored", []):
        try:
            date.fromisoformat(item.get("date", ""))
        except ValueError as exc:
            raise CardsError(f"unscored {item.get('title', '?')}: bad date {item.get('date')!r}") from exc
    ids: set[str] = set()
    for dash in data.get("dashboards", []):
        check_dashboard(dash, ids)


def check_category(cat: dict[str, Any], seen: set[str]) -> None:
    missing = CATEGORY_KEYS - cat.keys()
    if missing:
        raise CardsError(f"category {cat.get('id', '?')}: missing {sorted(missing)}")
    if cat["scale"] not in CUTOFFS:
        raise CardsError(f"category {cat['id']}: scale {cat['scale']!r} is not one of {sorted(CUTOFFS)}")
    if cat["id"] in seen:
        raise CardsError(f"category {cat['id']}: id used twice")
    seen.add(cat["id"])
    if not cat["scores"]:
        raise CardsError(f"category {cat['id']}: no scores")
    check_scores(cat)
    table = cat.get("table")
    if table and any(len(row) != len(table["columns"]) for row in table["rows"]):
        raise CardsError(f"category {cat['id']}: a table row does not match its columns")


def check_scores(cat: dict[str, Any]) -> None:
    last = ""
    for s in cat["scores"]:
        day = s.get("date", "")
        try:
            date.fromisoformat(day)
        except ValueError as exc:
            raise CardsError(f"category {cat['id']}: bad date {day!r}") from exc
        if day < last:
            raise CardsError(f"category {cat['id']}: scores out of date order at {day}")
        last = day
        value = s.get("value")
        if not isinstance(value, (int, float)) or not 0 <= value <= cat["scale"]:
            raise CardsError(f"category {cat['id']} {day}: value {value!r} not on 0..{cat['scale']}")


def check_dashboard(dash: dict[str, Any], ids: set[str]) -> None:
    kind = dash.get("kind", "wave")
    if kind not in ("wave", "build"):
        raise CardsError(f"dashboard {dash.get('id', '?')}: kind {kind!r} is not wave or build")
    missing = (BUILD_KEYS if kind == "build" else DASHBOARD_KEYS) - dash.keys()
    if missing:
        raise CardsError(f"dashboard {dash.get('id', '?')}: missing {sorted(missing)}")
    if dash["id"] in ids:
        raise CardsError(f"dashboard {dash['id']}: id used twice")
    ids.add(dash["id"])
    if not isinstance(dash.get("running", False), bool):
        raise CardsError(f"dashboard {dash['id']}: running must be true or false")
    if not STAMP.match(dash["start"]):
        raise CardsError(f"dashboard {dash['id']}: start {dash['start']!r} is not YYYY-MM-DDTHH:MM")
    if kind == "build":
        if "store" in dash:
            raise CardsError(f"dashboard {dash['id']}: a build dashboard has no store")
        if not STAMP.match(dash["end"]) or dash["end"] < dash["start"]:
            raise CardsError(f"dashboard {dash['id']}: end {dash['end']!r} is not YYYY-MM-DDTHH:MM after start")


def shown(score: dict[str, Any], cat: dict[str, Any]) -> str:
    return f"{letter(score['value'], cat['scale'])} ({score['value']})"


def slippage(data: dict[str, Any], kept: Path | None = None) -> list[str]:
    """One line per category: latest score, the one before and the change; a drop starts with SLIP."""
    lines = []
    for cat in data["categories"]:
        scores = cat["scores"]
        now = scores[-1]
        if len(scores) == 1:
            lines.append(f"{cat['title']}: {shown(now, cat)} on {now['date']} (first score)")
            continue
        before = scores[-2]
        delta = round(now["value"] - before["value"], 3)
        change = rubric_change(cat, before, now, kept)
        if change is not None:
            delta, why = change
        mark = "SLIP " if delta is not None and delta < 0 else ""
        lines.append(
            f"{mark}{cat['title']}: {shown(now, cat)} on {now['date']}, "
            f"{shown(before, cat)} on {before['date']} "
            + (f"({delta:+g})" if change is None else f"({round(now['value'] - before['value'], 3):+g}; {why})")
        )
    return lines


def rubric_change(
    cat: dict[str, Any], before: dict[str, Any], now: dict[str, Any], kept: Path | None
) -> tuple[float | None, str] | None:
    rubrics = [(s.get("provenance") or {}).get("rubric") for s in (before, now)]
    if before.get("method") != "v2" or now.get("method") != "v2" or rubrics[0] == rubrics[1]:
        return None
    if "scaled" in before or "scaled" in now:  # why: a scaled point is already on the newer scale (Website UX, ux-2)
        return None
    import report_cards_v2

    try:
        got = report_cards_v2.shared_areas(cat["id"], before, now, kept or report_cards_v2.KEPT)
    except (KeyError, OSError, ValueError) as err:
        return None, f"rubric {rubrics[0]} to {rubrics[1]}, not compared: {err}"
    if not got["areas"]:
        return None, f"rubric {rubrics[0]} to {rubrics[1]}, no area scored by both"
    delta = round(got["now"] - got["before"], 3)
    return delta, f"rubric {rubrics[0]} to {rubrics[1]}; the {len(got['areas'])} areas both score: {delta:+g}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("slippage")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "check":
            data = load_scores()
            import report_cards_v2

            problems = report_cards_v2.verify(data)
            for p in problems:
                print(f"report_cards_page: {p}", file=sys.stderr)
            print(f"scores.json: {len(data['categories'])} categories, {len(data.get('dashboards', []))} dashboards")
            return 1 if problems else 0
        if args.cmd == "slippage":
            lines = slippage(load_scores())
            print("\n".join(lines))
            return 1 if any(line.startswith("SLIP") for line in lines) else 0
        return 2
    except CardsError as exc:
        print(f"report_cards_page: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
