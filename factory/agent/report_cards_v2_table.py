"""Report card area tables: wiki/projects/kpi-v2.md."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

SHOWN = 3
# why: rows that explain a card's score without being scored; the card's value stays its grade
BREAKDOWN = {
    "code": (
        ("Size: files over their limit", "code_cost_size"),
        ("Habits", "code_cost_habits"),
        ("Untested modules", "code_cost_untested"),
        ("Long functions", "code_cost_longest_def"),
        ("Missing type hints", "code_cost_untyped"),
        ("Complexity", "code_cost_complex"),
        ("Too many arguments", "code_cost_args"),
        ("Swallowed exceptions", "code_cost_swallowed"),
        ("C and D files", "code_c_and_d_files"),
        ("A-range files", "code_a_range_files"),
        ("Files graded", "code_files"),
    ),
}
COST = "code_cost_"


def cost_score(cost: float, n: int) -> float:
    # why: each penalty's points lost, times the penalties counted, off 10: the rows then average to the card's score
    return max(10.0 - n * cost, 0.0)


def shown_points(points: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    # why: a point scaled from an earlier rubric cannot be split into areas of the rubric it was scaled to
    v2 = [p for p in points if p.get("method") == "v2" and "scaled" not in p]
    last: dict[str, Mapping[str, Any]] = {}
    for p in v2:
        last[p["date"]] = p
    return [last[d] for d in sorted(last)][-SHOWN:]


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def plain_name(key: str) -> str:
    # why: a measure's key in words for the portal: "tested_share" is "Tested share"
    return key.replace("_", " ").capitalize()


def figure(key: str, x: float) -> str:
    if key.endswith("_share"):
        return f"{x * 100:.1f}%"
    if float(x).is_integer():
        return str(int(x))
    return f"{x:.3g}" if abs(x) < 1 else f"{x:.1f}"


def with_recent(key: str, x: float, recent: Mapping[str, Any]) -> str:
    # why: a windowed measure reads "7.2% (window) · 9.7% recent"; a point with no recent block shows the window only
    if key not in recent:
        return f"{key} {figure(key, x)}"
    got = recent[key]
    return f"{key} {figure(key, x)} (window) · {figure(key, got['value']) + ' recent' if got else 'recent n/a'}"


def table(
    card: str,
    points: list[Mapping[str, Any]],
    scored: Callable[[Mapping[str, Any]], tuple[dict, dict]],
    recent_of: Callable[[Mapping[str, Any]], Mapping[str, Any]] | None = None,
) -> dict | None:
    shown = shown_points(points)
    if not shown:
        return None
    per = [scored(p) for p in shown]
    latest_measures, latest = per[-1]
    recent = recent_of(shown[-1]) if recent_of else {}
    columns = ["Area", *(day(p["date"]) for p in shown), f"Measured at {shown[-1]['provenance']['commit'][:9]}"]
    rows = []
    for a in latest["areas"]:
        cells: list[Any] = []
        for _, c in per:
            match = next((x for x in c["areas"] if x["area"] == a["area"]), None)
            cells.append("" if match is None or match["score"] is None else round(match["score"], 2))
        what = ", ".join(f"{with_recent(k, latest_measures[k], recent)} ({v:.1f})" for k, v in a["parts"].items())
        if a["not_measured"]:
            what += "; not measured: " + ", ".join(a["not_measured"])
        rows.append([a["area"], *cells, what])
    n = sum(1 for _, key in BREAKDOWN.get(card, ()) if key.startswith(COST))
    for name, key in BREAKDOWN.get(card, ()):
        # why: a point measured before a row's measure existed leaves its cell blank
        if key in latest_measures:
            cells = ["" if key not in m else breakdown_cell(key, m[key], n) for m, _ in per]
            what = f"{key} {figure(key, latest_measures[key])}"
            if key.startswith(COST):
                what += f" ({cost_score(latest_measures[key], n):.1f})"
            rows.append([name, *cells, what])
    return {"columns": columns, "rows": rows}


def breakdown_cell(key: str, x: float, n: int) -> float | int:
    return round(cost_score(x, n), 2) if key.startswith(COST) else cell(x)


def cell(x: float) -> float | int:
    return int(x) if float(x).is_integer() else round(x, 2)


def render(t: Mapping[str, Any]) -> str:
    rows = ",\n".join("          " + json.dumps(r, ensure_ascii=False) for r in t["rows"])
    return (
        '"table": {\n'
        f'        "columns": {json.dumps(t["columns"], ensure_ascii=False)},\n'
        f'        "rows": [\n{rows}\n        ]\n'
        "      }"
    )


def put(text: str, card: str, t: Mapping[str, Any]) -> str:
    # why: scores.json is edited as text so its hand layout and the other cards stay byte for byte
    start = text.index(f'"id": "{card}"')
    end = text.find("\n    }", start)
    at = text.find('"table": {', start, end)
    if at == -1:
        close = text.index("\n      ],", start) + len("\n      ],")
        return text[:close] + "\n      " + render(t) + "," + text[close:]
    depth, i = 0, text.index("{", at)
    while True:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            break
        i += 1
    return text[:at] + render(t) + text[i + 1 :]


def refresh(
    scores: Path,
    scored_for: Callable[[str], Callable[[Mapping[str, Any]], tuple[dict, dict]]],
    recent_for: Callable[[], Callable[[Mapping[str, Any]], Mapping[str, Any]]] | None = None,
) -> list[str]:
    text = scores.read_text(encoding="utf-8")
    done = []
    for cat in json.loads(text)["categories"]:
        try:
            t = table(cat["id"], cat["scores"], scored_for(cat["id"]), recent_for() if recent_for else None)
        except (OSError, KeyError, ValueError) as err:
            # why: a table that cannot be rebuilt keeps its old rows; `verify` reports the missing kept files
            print(f"{cat['id']}: area table not rebuilt: {err!r}", file=sys.stderr)
            continue
        if t is not None and t != cat.get("table"):
            text = put(text, cat["id"], t)
            done.append(cat["id"])
    if done:
        json.loads(text)
        scores.write_text(text, encoding="utf-8")
    return done
