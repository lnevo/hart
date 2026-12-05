#!/usr/bin/env python3
"""The earlier wave dashboards (claude.ai, retired 2026-11-30) as status portal projects: data/history.json.

Their data is the copy (~/.cache/hart/rc/dumps/data, $HART_RC_DUMPS) the report-card master page last took of each dashboard's store, one JSON file per document:
  <dumps>/<store>/lanes/*.json    {lane, short, scope, status, stage, pr, eta, updated, order}
  <dumps>/<store>/events/*.json   {at, text}
  <dumps>/<store>/samples/*.json  {at, mac_load1, mac_cpus, win_load1, win_cpus, sessions, subagents, ...}
Their times are HH:MM with no date: a time earlier than the dashboard's start falls on the next day (each ran under
24 hours). Which dashboards, with title, start and summary, comes from `dashboards` in docs/report-cards/scores.json.

Each becomes a project in the shape tools/status/work.py writes, so one page draws both. A dashboard whose copy is
missing is listed with its link only.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

DUMPS = Path(os.environ.get("HART_RC_DUMPS") or Path.home() / ".cache" / "hart" / "rc" / "dumps" / "data")
MERGED = re.compile(r"\bMerged #(\d+)")
DEPLOY = re.compile(r"\b(deploy|deployed)\b", re.I)


def stamp(hhmm: str, start: datetime) -> str:
    """HH:MM on the dashboard's clock as a full local time: the start's day, or the next day when earlier."""
    h, m = (int(x) for x in hhmm.split(":")[:2])
    t = start.replace(hour=h, minute=m, second=0)
    if t < start.replace(second=0) - timedelta(minutes=1):
        t += timedelta(days=1)
    return t.isoformat()


def docs(folder: Path) -> list[dict[str, Any]]:
    out = []
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append({"_id": f.stem, **d})
    return out


def kind(text: str) -> str:
    return "merge" if MERGED.search(text) else "deploy" if DEPLOY.search(text) else "note"


def project(dash: dict[str, Any], dumps: Path, start: datetime) -> dict[str, Any]:
    store = dumps / str(dash.get("store") or "")
    evs = []
    for e in docs(store / "events"):
        if not e.get("at"):
            continue
        text = str(e.get("text", ""))
        ev: dict[str, Any] = {"at": stamp(e["at"], start), "kind": kind(text), "text": text}
        m = MERGED.search(text)
        if m:
            ev["pr"] = int(m.group(1))
        evs.append(ev)
    evs.sort(key=lambda e: e["at"])
    lanes = []
    for ln in sorted(docs(store / "lanes"), key=lambda x: (x.get("order", 0), x["_id"])):
        raw = ln.get("pr")
        prs = [int(str(p)) for p in (raw if isinstance(raw, list) else [raw]) if str(p).isdigit()]
        lanes.append(
            {
                "id": ln["_id"],
                "name": ln.get("lane", ""),
                "short": ln.get("short", ""),
                "status": ln.get("status", "queued"),
                "text": ln.get("stage", "") or ln.get("scope", ""),
                "branch": "",
                "prs": prs,
                "eta": ln.get("eta", ""),
                "blocker": "",
                "started": start.isoformat(),
                "updated": stamp(ln["updated"], start) if ln.get("updated") else "",
            }
        )
    samples = [
        {"at": stamp(s["at"], start), "kind": "sample", **{k: v for k, v in s.items() if k not in ("at", "_id")}}
        for s in docs(store / "samples")
        if s.get("at")
    ]
    samples.sort(key=lambda s: s["at"])
    times = [e["at"] for e in evs] + [ln["updated"] for ln in lanes if ln["updated"]] + [s["at"] for s in samples]
    return {
        "id": dash["id"],
        "title": dash.get("title", dash["id"]),
        "status": "running" if dash.get("running") else "done",
        "page": dash.get("wiki", ""),
        "coordinator": "",
        "claims": [],
        "started": start.isoformat(),
        "ended": max(times) if times else "",
        "lanes": lanes,
        "timeline": evs,
        "samples": samples,
        "summary": dash.get("summary", ""),
        "link": dash.get("link", ""),
        "copied": store.is_dir(),
    }


def build(scores: dict[str, Any], dumps: Optional[Path] = None) -> dict[str, Any]:
    """{schema, projects}: every wave dashboard in scores.json (not the build sheets), newest first."""
    dumps = dumps or DUMPS
    out = []
    for dash in scores.get("dashboards", []):
        if dash.get("kind") == "build" or not dash.get("start"):
            continue
        start = datetime.fromisoformat(dash["start"]).astimezone()
        store = str(dash.get("store") or "")
        out.append(project({**dash, "store": store.removeprefix("data/")}, dumps, start))
    out.sort(key=lambda p: p["started"], reverse=True)
    return {"schema": 1, "projects": out}
