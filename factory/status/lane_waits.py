from __future__ import annotations

from collections.abc import Iterable, Mapping
import re
from datetime import datetime
from typing import Any

import summary
import unowned

OPEN = unowned.OPEN
CI = "CI check"
CI_FAILED = "CI check failed"
LANDING = "landing / merge queue"
BY_STATE = {"queued": "not started", "remote": "remote run", "ci": CI}

Lane = dict[str, Any]


def waits_on(ln: Mapping[str, Any], checks: Mapping[int, str]) -> str:
    status = ln.get("status", "")
    if status not in OPEN:
        return ""
    if status == "blocked":
        return str(ln.get("blocker") or "blocked")
    if status == "running":
        if ln.get("blocker"):  # why: job_lanes.fill sets it for a job that is lost or past its time
            return str(ln["blocker"])
        note = str(ln.get("text") or "")
        return f"agent working: {note}" if note and note != ln.get("what") else "agent working"
    if status != "review":
        return BY_STATE[status]
    states = [checks[n] for n in ln.get("prs") or [] if n in checks]
    if not states:
        return "review"
    if "fail" in states:
        return CI_FAILED
    return LANDING if all(s == "pass" for s in states) else CI


def state_of(ln: Mapping[str, Any], waits: str) -> str:
    status = str(ln.get("status", ""))
    if status == "review":
        return "in checks" if waits in (CI, CI_FAILED) else "in review"
    return str(ln.get("state") or {"remote": "running", "ci": "in checks"}.get(status, status))


def updated_at(ln: Mapping[str, Any]) -> float:
    ts = ln.get("updated") or ln.get("started") or ""
    return datetime.fromisoformat(ts).timestamp() if ts else float("-inf")


def lane_order(lanes: Iterable[Lane]) -> list[Lane]:
    lanes = list(lanes)
    rest = sorted((ln for ln in lanes if ln.get("status") not in OPEN), key=updated_at, reverse=True)
    return [ln for ln in lanes if ln.get("status") in OPEN] + rest


MERGED = ("merged", "done")


def is_planned(ln: Mapping[str, Any]) -> bool:
    return ln.get("status") == "queued" and not ln.get("started") and not ln.get("prs")


def planned_start(ln: Mapping[str, Any], lanes: Iterable[Mapping[str, Any]], cell: str, now: datetime) -> str:
    # why: the latest ETA among the lanes its 'Starts after' cell names, else now; in its own field, never over `started`
    ends = []
    for other in lanes:
        oid = str(other.get("id", ""))
        if oid and oid != ln.get("id") and re.search(rf"(?<![\w-]){re.escape(oid)}(?![\w-])", cell):
            # why: a merged lane ended at its merge time; its eta_at is left over
            merged = other.get("status") in MERGED
            end = (other.get("updated") or other.get("eta_at")) if merged else other.get("eta_at")
            if end:
                ends.append(str(end))
    return max(ends, key=lambda t: datetime.fromisoformat(t).timestamp()) if ends else now.isoformat(timespec="seconds")


def cell_of(cells: Mapping[str, str], lid: str) -> str:
    # why: a page's first cell can read "H0 Drift package" where the lane id is H0
    if lid in cells:
        return cells[lid]
    return next((c for k, c in cells.items() if k.split(" ", 1)[0] == lid), "")


def merged_span(lanes: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    # why: the page draws a project's merged lanes as one summary row: count, first start, last merge
    done = [ln for ln in lanes if ln.get("status") in MERGED]
    starts = [str(ln["started"]) for ln in done if ln.get("started")]
    ends = [str(ln["updated"]) for ln in done if ln.get("updated")]
    return {
        "n": len(done),
        "start": min(starts, key=lambda t: datetime.fromisoformat(t).timestamp()) if starts else "",
        "end": max(ends, key=lambda t: datetime.fromisoformat(t).timestamp()) if ends else "",
    }


def annotate(
    projects: list[dict[str, Any]],
    prs: Iterable[Mapping[str, Any]],
    starts_after: Mapping[str, Mapping[str, str]] | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    checks = {
        int(pr["number"]): summary.checks_state(pr.get("statusCheckRollup")) for pr in prs if pr.get("state") == "OPEN"
    }
    for p in projects:
        cells = (starts_after or {}).get(p["id"], {})
        for ln in p["lanes"]:
            ln["waits"] = waits_on(ln, checks)
            ln["state"] = state_of(ln, ln["waits"])
            if now is not None and is_planned(ln):
                ln["planned_start"] = planned_start(ln, p["lanes"], cell_of(cells, ln["id"]), now)
        p["merged_span"] = merged_span(p["lanes"])
        etas = [str(ln.get("eta_at") or "") for ln in p["lanes"] if ln.get("status") in OPEN]
        p["due_at"], p["unscheduled"] = unowned.latest(etas), etas.count("")
        p["lanes"] = lane_order(p["lanes"])
    return projects
