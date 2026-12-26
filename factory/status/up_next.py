"""The GM page's Up next list (lane L12 of archive/history/wiki/projects/gm-pages.md): open lanes in the desk's order, as work.json rows."""

from __future__ import annotations

from typing import Any

OPEN = ("running", "review", "queued", "blocked")  # why: the lane states that still have work ahead
PAGE = "/admin/super/#projects"


def order(row: dict[str, Any]) -> tuple[Any, ...]:
    # why: PRIO first (the desk's rank, 1 = first), then the sooner ETA; a lane with no PRIO or no ETA comes after
    prio, eta = row["prio"], row["eta_at"]
    return (prio is None, prio or 0, not eta, eta, row["project"], row["lane"])


def build(projects: list[dict[str, Any]], open_prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    urls = {p["number"]: p["url"] for p in open_prs}
    rows = []
    for p in projects:
        if p.get("status") != "running":
            continue
        for ln in p.get("lanes") or ():
            if ln.get("status") not in OPEN:
                continue
            prs = [n for n in ln.get("prs") or () if n in urls]
            prio = ln.get("prio")
            rows.append(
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
                }
            )
    return sorted(rows, key=order)
