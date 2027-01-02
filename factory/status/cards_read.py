"""The portal's report cards: the old scores, then the nightly results (archive/history/wiki/projects/rerail.md, W8b)."""

from __future__ import annotations

import copy
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SANE = 1e12  # why: far above any count of lines, minutes or files
KEPT = "docs/report-cards"
NIGHTLY = "nightly.jsonl"  # why: factory/agent/report_cards_nightly.py writes it, outside git
LATE_DAYS = 2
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
    "ci_minutes_1_day": "CI minutes, last 24 hours",
    "median_hours_to_merge": "Median hours to merge",
    "factory_only_merge_share": "Factory-only merge share",
}
# why: the names of Agent experience's nightly numbers, scored or not; a missing one shows as not measured
AX = {
    "helpers_finished_share": "Helpers that finish",
    "named_agent_launch_share": "Launches with a named agent, review forks and web page readers left out",
    "helper_launches": "Helper launches, review forks and web page readers left out",
    "review_fork_launches": "Code review forks",
    "web_reader_launches": "Web page readers",
    "sessions_context_full_share": "Sessions whose context reached 85%",
    "engineers_context_full_share": "Cloud and Windows Engineers at 85% context or more, last reading",
    "ready_own_steps_pass_share": "make ready runs not stopped by the tool itself",
    "ready_pass_share": "make ready runs that pass",
    "session_start_hook_seconds": "Session start hooks, median seconds",
    "fixable_failed_call_share": "Failed calls we could fix",
    "context_tokens_fresh_start_interactive": "Context at a fresh start, interactive sessions, median tokens",
    "context_tokens_fresh_start_sdk_cli": "Context at a fresh start, sdk-cli runs, median tokens",
    "context_tokens_after_clear": "Context after a clear, median tokens",
    "context_tokens_helper_start": "Context at a helper agent's start, median tokens",
    "skills_used_1_day": "Our skills used in 24 hours",
    "skills_unused_30_days": "Our skills unused in 30 days",
    "jobs_merged": "Jobs merged",
    "jobs_closed_or_ended": "Jobs closed or ended without a merge",
    "agents_at_once_peak": "Most agents at once",
}
AX_TITLE = "Agent experience, last 24 hours, Mac sessions only"
AX_WHAT = (
    "Nightly numbers from the Mac's own agent sessions, last 24 hours: how well agents are managed and how easy their "
    "work is. Scored by script on a night when all six scored measures were read."
)
COUNTS_HEAD = "Counts, not scored"
COUNTS_SCORED_HEAD = "Numbers behind the score, and others"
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


def day(built: str | None = None) -> date:
    # why: the owner's day: an evening build is already tomorrow in UTC
    when = datetime.fromisoformat(built) if built else datetime.now(NEW_YORK)
    return when.astimezone(NEW_YORK).date()


def score(x: Any) -> bool:
    # why: NaN and infinity fail the comparison
    return x is None or (number(x) and 0 <= x <= 10)


def measure(x: Any) -> bool:
    return x is None or (number(x) and abs(x) <= SANE)


def writable(value: Any) -> bool:
    # why: a lone surrogate reads as JSON and then stops the portal's UTF-8 write
    todo = [value]
    while todo:
        x = todo.pop()
        if isinstance(x, str):
            try:
                x.encode("utf-8")
            except UnicodeEncodeError:
                return False
        elif isinstance(x, dict):
            todo += [*x.keys(), *x.values()]
        elif isinstance(x, list):
            todo += x
    return True


def usable_area(a: Any) -> bool:
    return (
        isinstance(a, dict)
        and isinstance(a.get("area"), str)
        and score(a.get("score"))
        and isinstance(a.get("parts"), dict)
        and all(score(p) for p in a["parts"].values())
        and isinstance(a.get("not_measured"), list)
        and all(isinstance(k, str) for k in a["not_measured"])
    )


def usable_card(c: Any) -> bool:
    return (
        isinstance(c, dict)
        and isinstance(c.get("label"), str)
        and "value" in c
        and score(c["value"])
        and isinstance(c.get("measures"), dict)
        and all(measure(m) for m in c["measures"].values())
        and isinstance(c.get("breakdown"), dict)
        and isinstance(c["breakdown"].get("areas"), list)
        and all(usable_area(a) for a in c["breakdown"]["areas"])
        and (c["value"] is None or c["breakdown"]["areas"] != [])
    )


def usable(line: Any, today: date) -> bool:
    if not isinstance(line, dict) or not isinstance(line.get("cards"), dict):
        return False
    text = line.get("date")
    if not isinstance(text, str) or not DAY.fullmatch(text):
        return False
    try:
        if date.fromisoformat(text) > today + timedelta(days=1):
            return False
    except ValueError:
        return False
    return all(usable_card(c) for c in line["cards"].values()) and writable(line)


def nightly_lines(folder: Path | None = None, today: date | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    today = today or day()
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
        if usable(line, today):
            lines.append(line)
        else:
            warnings.append(f"report cards: {NIGHTLY} line {n} left out: not a nightly result")
    return sorted(lines, key=lambda x: x["date"]), warnings


def results(lines: Lines, card: str) -> list[tuple[str, Mapping[str, Any]]]:
    by_day = {x["date"]: x["cards"][card] for x in lines if card in x["cards"]}
    return sorted(by_day.items())


def scored(lines: Lines, card: str) -> list[tuple[str, Mapping[str, Any]]]:
    # why: the score, its area table, its text and its detail are of one night
    return [(d, c) for d, c in results(lines, card) if c["value"] is not None]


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
                    {"name": AX.get(k) or words(k), "shown": shown(k, got["measures"].get(k)), "points": parts.get(k)}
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


def count_rows(names: Mapping[str, str], measures: Mapping[str, Any]) -> list[dict[str, Any]]:
    keys = [*names, *(k for k in measures if k not in names)]
    return [{"name": names.get(k, words(k)), "shown": shown(k, measures.get(k))} for k in keys]


def ax_unscored(lines: Lines) -> tuple[str, Mapping[str, Any]] | None:
    got = results(lines, "ax")
    return got[-1] if got and not scored(lines, "ax") else None


def ax_names(card: Mapping[str, Any]) -> dict[str, str]:
    # why: a guard's row is named by its rule, so a log that was not read leaves no row of its own
    failed = {"ax", "guards"} & set(card["breakdown"].get("errors") or ())
    return AX | ({"guard_rules": "Guard rules"} if failed else {})


def counts(lines: Lines, today: date) -> list[dict[str, Any]]:
    lean, ax = results(lines, "lean"), results(lines, "ax")
    # why: the ax card's own panel has the id card-ax
    found = [("lean", "Lean factory", LEAN, lean[-1])] if lean else []
    found += [("ax-counts", AX_TITLE, ax_names(ax[-1][1]), ax[-1])] if ax else []
    return [
        {
            "id": i,
            "title": title,
            "head": COUNTS_HEAD if card["value"] is None else COUNTS_SCORED_HEAD,
            "date": d,
            "late": late(d, today),
            "rows": count_rows(names, card["measures"]),
        }
        for i, title, names, (d, card) in found
    ]


def join(scores: Mapping[str, Any], lines: Lines, today: date) -> dict[str, Any]:
    # why: a point's `line` is what it compares with, a nightly label or an old point's scoring method
    data = copy.deepcopy(dict(scores))
    for cat in data.get("categories", []):
        points = [{**p, "line": p.get("method", "")} for p in cat.get("scores") or []]
        got, nights = results(lines, cat["id"]), scored(lines, cat["id"])
        points += [
            {"date": d, "value": c["value"], "label": c["label"], "line": c["label"], "nightly": True}
            for d, c in nights
        ]
        cat["scores"] = sorted(points, key=lambda p: p.get("date", ""))
        if not cat["scores"]:
            continue
        if cat["id"] == "ax":
            cat.pop("notes", None)  # why: they are about the old scoring
        if cat["id"] == "ax" and not nights:
            # why: the old score, text and table are of another scoring; only the history keeps the old points
            night, card = got[-1] if got else ("", {"label": ""})
            mark = "late" if night and late(night, today) else ""
            cat["current"] = {"value": None, "date": night, "measured": True, "line": card["label"], "mark": mark}
            cat["what"] = AX_WHAT
            cat.pop("table", None)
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
        if got and got[-1][1]["value"] is None and got[-1][0] > last.get("date", ""):
            cat["current"]["unscored"] = got[-1][0]
        # why: the old area table and card text are about the old scoring
        newest = breakdown(*nights[-1]) if nightly else None
        if newest:
            cat["table"] = area_table(newest)
            if cat["id"] != "code":  # why: the code card's text still says what its one area is
                names = ", ".join(a["area"] for a in newest["areas"])
                cat["what"] = f"Scored nightly by script: the mean of its areas ({names})."
    data["counts"] = counts(lines, today)
    return data


def detail(scores: Mapping[str, Any], lines: Lines, read: Reader) -> dict[str, Any]:
    # why: the portal's cards-detail.json: each card's newest nightly breakdown, or the one kept in git
    try:
        kept = json.loads(read(f"{KEPT}/breakdowns.json"))
    except (OSError, ValueError):
        kept = {}
    cards: dict[str, Any] = {}
    for cat in scores.get("categories", []):
        points = cat.get("scores") or []
        latest = points[-1] if points else {}
        # why: the kept breakdown is of the last old point, so it wins when that point is the newest
        nights = scored(lines, cat["id"]) if latest.get("nightly") else []
        got = breakdown(*nights[-1]) if nights else kept.get(cat["id"])
        no_score = cat["id"] == "ax" and not nights
        if no_score:
            got = None
        if no_score and (ax := ax_unscored(lines)):
            rows = [{**row, "points": None} for row in count_rows(ax_names(ax[1]), ax[1]["measures"])]
            one = {"area": AX_TITLE, "score": None, "grade": None, "measures": rows}
            got = {"date": ax[0], "areas": [one], "incomplete": []}
        why = None
        if not got:
            why = "no score yet" if no_score or not latest else "scored by hand, with no kept measures"
            if nights:
                why = f"the nightly run of {nights[-1][0]} kept no areas"
        cards[cat["id"]] = {"breakdown": got, "why": why}
    return {"cards": cards}
