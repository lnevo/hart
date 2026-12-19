#!/usr/bin/env hart-python
"""Each report card's latest area breakdown and score history: data/cards-detail.json (status portal).

  {"format": 1, "ref": <origin/main sha>, "cards": {<id>: {
      "latest":    {date, value, label, provenance, wiki, link},
      "breakdown": {value, raw, lift, letter, incomplete, areas: [{area, weight, score, grade, measures: [
                       {key, name, value, shown, target, table, points}]}]} | null,
      "why":       what is missing when breakdown is null,
      "history":   [{date, value, label}]}}}

The breakdown is report_cards_v2.py's own score(), run on the point's kept inputs (docs/report-cards/rubrics/<rubric>.toml and
measures/<commit>-<measures>.json, from provenance); this module holds no formula. Room for later detail: a card or a
measure may gain keys, and `format` changes only when a key is renamed or removed. The inputs are committed files, so the
result depends on the origin/main sha alone: the build keeps it under that sha (see `cached`).
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

FORMAT = 1
KEPT = "docs/report-cards"
V2 = Path(__file__).resolve().parents[1] / "agent" / "report_cards_v2.py"
Reader = Callable[[str], str]


def history(scores: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{"date": s["date"], "value": s["value"], "label": s.get("label", "")} for s in scores]


def inputs(card: str, point: Mapping[str, Any], read: Reader) -> tuple[dict[str, Any] | None, str | None]:
    """The v2 job for one point, or why there is none."""
    prov = point.get("provenance")
    if not prov:
        return None, "scored by hand, with no kept measures"
    try:
        measures = json.loads(read(f"{KEPT}/measures/{prov['commit']}-{prov['measures']}.json"))
        rubric = read(f"{KEPT}/rubrics/{prov['rubric']}.toml")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None, "its measures or rubric file is not kept"
    return {"card": card, "measures": measures, "rubric": rubric}, None


def run_v2(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # why: report_cards_v2 needs a newer Python and imports the measure code; one run breaks down every card
    done = subprocess.run(
        [sys.executable, str(V2), "breakdown"],
        input=json.dumps(jobs),
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return json.loads(done.stdout)


def build(
    scores: Mapping[str, Any], ref: str, read: Reader, run: Callable[[list[dict[str, Any]]], list[Any]] = run_v2
) -> dict[str, Any]:
    cards: dict[str, Any] = {}
    jobs: list[dict[str, Any]] = []
    for cat in scores.get("categories", []):
        points = cat.get("scores") or []
        latest = points[-1] if points else {}
        job, why = inputs(cat["id"], latest, read) if latest else (None, "no score yet")
        cards[cat["id"]] = {
            "latest": {
                **{k: latest.get(k) for k in ("date", "value", "label", "provenance")},
                "wiki": cat.get("wiki"),
                "link": cat.get("link"),
            },
            "breakdown": None,
            "why": why,
            "history": history(points),
        }
        if job:
            jobs.append(job)
    for job, got in zip(jobs, run(jobs) if jobs else []):
        cards[job["card"]]["breakdown"] = got
    return {"format": FORMAT, "ref": ref, "cards": cards}


def cached(dest: Path, ref: str) -> dict[str, Any] | None:
    """The last build's file when it is for this origin/main sha."""
    try:
        got = json.loads(dest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("ref") == ref and got.get("format") == FORMAT else None
