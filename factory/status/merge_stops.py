"""What is wrong on GitHub, for the portal's bell, the sessions' owner alarms and make orient: what stops every merge (a
red main, a serious CodeQL alert, a leaked secret: make land refuses while it lasts) and a Dependabot alert. Read from
GitHub each time, so an alert ends when GitHub says so and shows as resolved for a day."""

from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import gh_gate
import work_model
from work_model import Run

CACHE = Path.home() / ".cache" / "hart" / "status" / "merge-stops-cache.json"
TTL = 180
SHOWN = timedelta(hours=24)
# why: make land (factory/ship_merge.py) stops on the same two
RED = ("failure", "cancelled", "timed_out", "startup_failure", "action_required")
SERIOUS = ("critical", "high", "error")
KINDS = {
    "code-scanning": ("CodeQL", "codeql"),
    "secret-scanning": ("Leaked secret", "secret"),
    "dependabot": ("Dependabot", "dependabot"),
}
ENDED = ("fixed_at", "dismissed_at", "auto_dismissed_at", "resolved_at", "updated_at")


def when(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds") if ts else ""


def stop(ident: str, what: str, at: str, ended: str, url: str) -> dict[str, str]:
    return {"id": ident, "what": what, "at": when(at), "ended": when(ended), "url": url}


def red_mains(runs: list[dict[str, Any]]) -> list[dict[str, str]]:
    """One stop for each unbroken row of failed runs, from its first failure to the run that passed after it."""
    out: list[dict[str, str]] = []
    first: dict[str, Any] | None = None
    for run in sorted((r for r in runs if r["status"] == "completed"), key=lambda r: r["createdAt"]):
        red = run["conclusion"] in RED
        if red and first is None:
            first = run
        elif not red and first is not None:
            out.append(red_main(first, run["updatedAt"]))
            first = None
    return out + ([red_main(first, "")] if first else [])


def red_main(first: dict[str, Any], ended: str) -> dict[str, str]:
    return stop(f"main-red-{first['databaseId']}", "Main's checks failed", first["updatedAt"], ended, first["url"])


def alerts(kind: str, found: list[dict[str, Any]]) -> list[dict[str, str]]:
    out = []
    for a in found:
        rule = a.get("rule") or {}
        if kind == "code-scanning" and (rule.get("security_severity_level") or rule.get("severity")) not in SERIOUS:
            continue
        name, prefix = KINDS[kind]
        ended = "" if a["state"] == "open" else next(a[k] for k in ENDED if a.get(k))
        advisory = a.get("security_advisory") or {}
        what = rule.get("description") or a.get("secret_type_display_name") or advisory.get("summary") or ""
        out.append(stop(f"{prefix}-{a['number']}", f"{name}: {what}", a["created_at"], ended, a["html_url"]))
    return out


def ask(run: Run, *cmd: str) -> list[dict[str, Any]]:
    done = run(["gh", *cmd], capture_output=True, text=True, check=True, timeout=60, cwd=str(work_model.REPO))
    found: list[dict[str, Any]] = json.loads(done.stdout)
    return found


def saved(cache: Path = CACHE) -> tuple[float, list[dict[str, str]]]:
    """When GitHub last answered (epoch seconds) and what it said; the portal's minute build keeps it fresh."""
    try:
        last = json.loads(cache.read_text(encoding="utf-8"))
        return float(last["at"]), last["stops"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0, []


def read(run: Run = gh_gate.run, cache: Path = CACHE, clock: float | None = None) -> list[dict[str, str]]:
    stamp = time.time() if clock is None else clock
    at, kept = saved(cache)
    if 0 <= stamp - at < TTL:
        return kept
    fields = "databaseId,status,conclusion,createdAt,updatedAt,url"
    try:
        main = ("--workflow", "check.yml", "--branch", "main", "--event", "push", "--limit", "100")
        stops = red_mains(ask(run, "run", "list", *main, "--json", fields))
        for kind in KINDS:
            url = f"repos/{{owner}}/{{repo}}/{kind}/alerts?per_page=100&sort=updated&direction=desc"
            stops += alerts(kind, ask(run, "api", url))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, StopIteration):
        return kept  # why: an alert must not look resolved because GitHub did not answer
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"at": stamp, "stops": stops}), encoding="utf-8")
    return stops


def shown(stops: list[dict[str, str]], now: datetime) -> list[dict[str, str]]:
    return [s for s in stops if not s["ended"] or now - datetime.fromisoformat(s["ended"]) < SHOWN]
