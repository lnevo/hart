from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import events
import github_prs
import work_model
from work_model import ARCHIVED as ARCHIVED, DAYS, PROJECTS, REF, Run


def wiki_pages(run: Run = subprocess.run, folder: str = PROJECTS, only: set[str] | None = None) -> dict[str, str]:
    # why: {slug: page text} for <folder>*.md on origin/main (the `only` slugs if given); {} when git cannot
    # answer.
    try:
        return read_pages(run, folder, only)
    except (OSError, subprocess.SubprocessError):
        return {}


def read_pages(run: Run = subprocess.run, folder: str = PROJECTS, only: set[str] | None = None) -> dict[str, str]:
    names = run(
        ["git", "-C", str(work_model.REPO), "ls-tree", "--name-only", REF, folder],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    ).stdout.split()
    out = {}
    for name in names:
        if name.endswith(".md") and (only is None or Path(name).stem in only):
            out[Path(name).stem] = run(
                ["git", "-C", str(work_model.REPO), "show", f"{REF}:{name}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=20,
            ).stdout
    return out


# ---- GitHub ----


def pull_requests(run: Run = subprocess.run, now: datetime | None = None) -> list[dict[str, Any]] | None:
    # why: Open PRs and PRs updated in the last DAYS, newest first; None when gh fails (the page then says
    # GitHub was not read).
    return github_prs.read(run, now or events.now(), DAYS, str(work_model.REPO))


def local(ts: str | None) -> str:
    # why: A GitHub UTC time as local ISO with offset; '' for none.
    if not ts:
        return ""
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")


# why: a cancelled, skipped or neutral run says nothing about main; the last pass or fail does.
NO_VERDICT = frozenset({"cancelled", "skipped", "neutral"})


def main_ci(run: Run = subprocess.run, now: datetime | None = None) -> dict[str, Any] | None:
    # why: Main's last push runs of check.yml and today's commits on origin/main; None when GitHub cannot
    # answer.
    try:
        out = run(
            [
                "gh",
                "run",
                "list",
                "--repo",
                "lnevo/hart",
                "--workflow",
                "check.yml",
                "--branch",
                "main",
                "--event",
                "push",
                "--limit",
                "10",
                "--json",
                "conclusion,status,createdAt,updatedAt,headSha,url",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            cwd=str(work_model.REPO),
        ).stdout
        runs = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(runs, list) or not runs:
        return None
    done = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in NO_VERDICT]
    mins = sorted(
        (
            datetime.fromisoformat(r["updatedAt"].replace("Z", "+00:00"))
            - datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00"))
        ).total_seconds()
        / 60
        for r in done
    )
    last = runs[0]
    last_done = done[0] if done else {}
    midnight = (now or datetime.now().astimezone()).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        today = int(
            run(
                [
                    "git",
                    "-C",
                    str(work_model.REPO),
                    "rev-list",
                    "--count",
                    f"--since={midnight.isoformat()}",
                    "origin/main",
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=20,
            ).stdout.strip()
            or 0
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        today = None
    return {
        "status": last.get("status"),
        "conclusion": last.get("conclusion"),
        "at": local(last.get("createdAt")),
        "sha": last.get("headSha", "")[:12],
        "url": last.get("url", ""),
        "done_conclusion": last_done.get("conclusion"),
        "done_at": local(last_done.get("createdAt")),
        "done_url": last_done.get("url", ""),
        "median_min": round(mins[len(mins) // 2], 1) if mins else None,
        "commits_today": today,
        "nightly": nightly_ci(run),
    }


# why: nightly.yml has 8 slots a day and cancels 7; 40 runs reach back about 5 days to a run with a verdict
NIGHTLY_LIMIT = 40


def nightly_ci(run: Run = subprocess.run) -> dict[str, Any] | None:
    try:
        out = run(
            [
                *("gh", "run", "list", "--repo", "lnevo/hart", "--workflow", "nightly.yml", "--branch", "main"),
                *("--status", "completed", "--limit", str(NIGHTLY_LIMIT), "--json", "conclusion,createdAt,url"),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            cwd=str(work_model.REPO),
        ).stdout
        runs = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    done = [r for r in runs if r.get("conclusion") not in NO_VERDICT] if isinstance(runs, list) else []
    if not done:
        return None
    return {
        "conclusion": done[0].get("conclusion"),
        "at": local(done[0].get("createdAt")),
        "url": done[0].get("url", ""),
    }
