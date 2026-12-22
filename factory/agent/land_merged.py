"""make land's merge mark, early return and first-red notice: ADR-042 decision 5 (D1222-9584)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

MERGED, RESULT = ".merged", ".result"
UNWATCHED = 5  # why: land_wait.UNWATCHED_EXIT
FAILED = ("failure", "timed_out", "startup_failure")  # why: owner_notify.FAILED, what counts as red for a notice


def log_dir() -> Path:
    return Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")


def mark(path: Path, sha: str) -> str:
    # why: '' when written; else the line the land log shows, and land-wait then waits for the result
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sha": sha, "at": time.time()}), encoding="utf-8")
    except OSError as e:
        return f"merge mark not written ({e}): make land-wait waits for main's push run"
    return ""


def mid_watch(number: int, folder: Path | None = None, running: Callable[[int, Path], object] | None = None) -> bool:
    # why: merged and main's push run still watched by a live job; a killed job's mark leaves the sweep to run
    base = folder or log_dir()
    if not (base / f"{number}{MERGED}").exists() or (base / f"{number}{RESULT}").exists():
        return False
    if running is None:
        from land_job import job_pid as running  # noqa: PLC0415  # why: land_job runs ps; housekeeping loads it here
    return running(number, base) is not None


def merged_sha(path: Path) -> str:
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("sha") or "")
    except (OSError, ValueError, AttributeError):
        return ""


@dataclass(frozen=True)
class Job:
    folder: Path
    running: Callable[[], bool]  # why: the land job's PID file names a live land.py
    fallback: Callable[[], int]  # why: no job and no file: pr_watch reads GitHub
    sleep: Callable[[float], None] = time.sleep


def wait(number: int, job: Job, *, main: bool = False) -> int:
    # why: the result's code; else 0 at the merge mark unless `main` (MAIN=1); 2 when the job left neither
    folder, running, sleep = job.folder, job.running, job.sleep
    result, merged, log = folder / f"{number}{RESULT}", folder / f"{number}{MERGED}", folder / f"{number}.log"

    def done() -> bool:
        return result.exists() or (not main and merged.exists())

    if main and merged.exists() and not result.exists() and not running():
        # why: MAIN=1's 0 means main green; a job that died after the merge never read main's run
        print(f"#{number} merged but its land job ended with no result: main's run not watched; log: {log}")
        return UNWATCHED
    if not done() and not running():
        # why: no land job drives this PR (a draft, or one merged by hand): watch GitHub itself
        return job.fallback()
    while not done() and running():
        sleep(5)
    if result.exists():
        try:
            code = int(json.loads(result.read_text(encoding="utf-8"))["code"])
        except (OSError, ValueError, KeyError, TypeError):
            print(f"no result for a land of #{number} in {result}: see {log}")
            return 2
        print(f"the land of #{number} ended with exit {code}; log: {log}")
        return code
    if not main and merged.exists():
        print(
            f"#{number} merged at {merged_sha(merged)[:12] or 'its merge commit'}; the land job still watches main's "
            f"push run (log: {log}) and deploys the website once it passes; do not deploy by hand before then. A "
            f"red main still blocks make land and deploys; make land-wait PR={number} MAIN=1 waits for the run."
        )
        return 0
    print(f"no result for a land of #{number} in {result}: see {log}")
    return 2


def red_text(number: int, lander: str, run: dict[str, Any]) -> str:
    return (
        f"main's check failed on run {run.get('databaseId')} ({run.get('url')}) after PR #{number} merged, landed "
        f"by {lander or 'an unknown session'}: main needs a fix before more lands (PR #{number} fixes forward or one PR "
        "reverts it)."
    )


def streak_start(runs: list[dict[str, Any]]) -> Any:
    # why: owner_notify.main_red's streak, newest first: the first failed run of the red streak, or None
    finished = [r for r in runs if r.get("conclusion") in ("success", *FAILED) and r.get("event", "push") == "push"]
    streak = []
    for r in finished:
        if r.get("conclusion") not in FAILED:
            break
        streak.append(r)
    return streak[-1].get("databaseId") if streak else None


def alert_red(events: ModuleType, number: int, lander: str, run: dict[str, Any], folder: Path | None) -> str:
    # why: keyed as owner_notify.main_red keys its two-in-a-row notice, so the same red run raises one notice
    text = red_text(number, lander, run)
    events.append("notice", text, trigger="main-red", key=f"main-red:{run.get('databaseId')}", folder=folder, pr=number)
    return text


def red_notice(gh: Callable[[list[str]], str], run: dict[str, Any]) -> str:
    # why: '' when this run starts the red streak; else why no notice (not a failure, or main was red before)
    if run.get("conclusion") not in FAILED:
        return f"main's run ended {run.get('conclusion')}, not a failure: no owner notice"
    try:
        runs = json.loads(gh(["run", "list", "--workflow", "check", "--branch", "main", "--limit", "20",
                              "--json", "databaseId,conclusion,status,event"]))  # fmt: skip
    except Exception:  # noqa: BLE001  # why: a run list that cannot be read raises the notice anyway
        return ""
    first = streak_start(runs if isinstance(runs, list) else [])
    if first is not None and first != run.get("databaseId"):
        return f"main was already red since run {first}: that run's notice stands, none raised for this merge"
    return ""


def lander_name(holds: ModuleType | None) -> str:
    try:
        return str(holds.session_name()) if holds is not None else ""
    except Exception:  # noqa: BLE001  # why: a name is a courtesy in the notice; the land goes on without it
        return ""
