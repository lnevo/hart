"""The GM page's Up next list (lane L12 of archive/history/wiki/projects/gm-pages.md): open lanes in their page's order, as work.json rows."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from lane_table import STARTS_COLUMNS, lane_cells, lane_states, lane_whats, multi_id, state_kind

OPEN = ("running", "review", "queued", "blocked")  # why: the lane states that still have work ahead
PAGE = "/admin/super/#projects"
AFTER = re.compile(r"\bafter\b[^.;]*", re.I)  # why: a State cell also names lanes this one does not wait for


def short(cells: Mapping[str, str]) -> dict[str, str]:
    # why: a first cell can read "H0 Drift package" where the lane id is H0
    return {k.split(" ", 1)[0]: v for k, v in cells.items() if not multi_id(k)}


def place(lane: str, rows: list[str]) -> int:
    # why: a part (W3c-3a) stands where its row (W3c) does; a lane with no row comes last
    name = lane.casefold()
    found = [r for r in rows if name == r.casefold() or name.startswith(r.casefold() + "-")]
    return rows.index(max(found, key=len)) if found else len(rows)


def start(ln: dict[str, Any], waited: Mapping[str, str], cell: str, now: datetime | None) -> tuple[str, str]:
    """When a lane started or will start, else what is known of it; never "now"."""
    if ln.get("started"):
        return ln["started"], ""
    named = [i for i in waited if i != ln["id"] and re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", cell, re.I)]
    if not named:
        return "", "start not known"
    ends = [datetime.fromisoformat(waited[i]) for i in named if waited[i]]
    if now is not None and len(ends) == len(named) and max(ends) > now:
        return max(ends).isoformat(timespec="seconds"), ""
    return "", f"after {', '.join(named)}"


CHANNEL_PR = 2780  # why: the Cloud crew's channel is an open PR that is never merged, so it is never up next


def build(
    projects: list[dict[str, Any]],
    open_prs: list[dict[str, Any]],
    pages: Mapping[str, str] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    urls = {p["number"]: p["url"] for p in open_prs}
    out = []
    for p in sorted(projects, key=lambda p: str(p["id"])):
        if p.get("status") != "running":
            continue
        text = (pages or {}).get(p["id"], "")
        states, starts = short(lane_states(text)), short(lane_cells(text, STARTS_COLUMNS))
        rows = list(short(lane_whats(text)) | states)
        lanes = p.get("lanes") or ()
        begun = {ln["id"].casefold() for ln in lanes}
        # why: the lanes and page rows that are not finished, each with its ETA
        waited = {r: "" for r, s in states.items() if state_kind(s) == "open" and r.casefold() not in begun}
        waited |= {ln["id"]: ln.get("eta_at") or "" for ln in lanes if ln.get("status") in OPEN}
        still = sorted((ln for ln in lanes if ln.get("status") in OPEN), key=lambda ln: place(ln["id"], rows))
        still = [ln for ln in still if list(ln.get("prs") or ()) != [CHANNEL_PR]]
        for order, ln in enumerate(still):
            prs = [n for n in ln.get("prs") or () if n in urls]
            prio = ln.get("prio")
            cell = " ".join([starts.get(ln["id"], ""), *AFTER.findall(states.get(ln["id"], ""))])
            start_at, start_text = start(ln, waited, cell, now)
            out.append(
                {
                    "project": p["id"],
                    "lane": ln["id"],
                    "title": ln.get("what") or ln.get("text") or ln["id"],
                    "state": ln["status"],
                    "eta": ln.get("eta") or "",
                    "eta_at": ln.get("eta_at") or "",
                    "prio": prio if type(prio) is int else None,
                    "pr": prs[-1] if prs else None,
                    "url": urls[prs[-1]] if prs else PAGE,
                    "order": order,
                    "start_at": start_at,
                    "start_text": start_text,
                }
            )
    return out
