from __future__ import annotations

from collections.abc import Iterable, Mapping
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


def updated_at(ln: Mapping[str, Any]) -> float:
    ts = ln.get("updated") or ln.get("started") or ""
    return datetime.fromisoformat(ts).timestamp() if ts else float("-inf")


def lane_order(lanes: Iterable[Lane]) -> list[Lane]:
    lanes = list(lanes)
    rest = sorted((ln for ln in lanes if ln.get("status") not in OPEN), key=updated_at, reverse=True)
    return [ln for ln in lanes if ln.get("status") in OPEN] + rest


def annotate(projects: list[dict[str, Any]], prs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    checks = {
        int(pr["number"]): summary.checks_state(pr.get("statusCheckRollup")) for pr in prs if pr.get("state") == "OPEN"
    }
    for p in projects:
        for ln in p["lanes"]:
            ln["waits"] = waits_on(ln, checks)
        p["lanes"] = lane_order(p["lanes"])
    return projects
