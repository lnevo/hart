from __future__ import annotations

import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import events
import gh_gate
import git_batch
import github_prs
import work_model
from work_model import DAYS, PROJECTS, REF, Run


def wiki_pages(run: Run = subprocess.run, folder: str = PROJECTS, only: set[str] | None = None) -> dict[str, str]:
    # why: {slug: page text} for <folder>*.md on origin/main (the `only` slugs if given); {} when git cannot answer.
    try:
        # why: the real git goes through one batch reader at one sha, cached by it; a fake `run` keeps the old calls
        if run is subprocess.run:
            return batch_pages(git_batch.shared(work_model.REPO, REF), folder, only)
        return read_pages(run, folder, only)
    except (OSError, subprocess.SubprocessError):
        return {}


def batch_pages(reader: git_batch.Reader, folder: str, only: set[str] | None) -> dict[str, str]:
    return {
        Path(name).stem: reader.read(name)
        for name in reader.names(folder)
        if name.endswith(".md") and (only is None or Path(name).stem in only)
    }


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


def portal_prs(run: Run = gh_gate.run, now: datetime | None = None) -> list[dict[str, Any]] | None:
    # why: Open PRs and PRs updated in the last DAYS, newest first; None when gh fails (the page then says GitHub was not read).
    return github_prs.read(run, now or events.now(), DAYS, str(work_model.REPO))


def local(ts: str | None) -> str:
    # why: A GitHub UTC time as local ISO with offset; '' for none.
    if not ts:
        return ""
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")


# why: a cancelled, skipped or neutral run says nothing about main; the last pass or fail does.
NO_VERDICT = frozenset({"cancelled", "skipped", "neutral"})


MAIN_CI_CACHE = Path.home() / ".cache" / "hart" / "status" / "main-ci-cache.json"
MAIN_CI_TTL = 180  # why: the portal builds every minute and main's runs change a few times an hour; 2 gh calls a minute became 2 every 3 minutes


def cached_main_ci(path: Path, ttl: float, clock: float) -> dict[str, Any] | None:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if 0 <= clock - float(saved["at"]) < ttl and isinstance(saved["ci"], dict):
            return saved["ci"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def main_ci(
    run: Run = gh_gate.run, now: datetime | None = None, cache: Path | None = None, clock: float | None = None
) -> dict[str, Any] | None:
    # why: Main's last push runs of check.yml and today's commits on origin/main; None when GitHub cannot answer.
    # why: the real reader keeps its answer MAIN_CI_TTL seconds in a file; a fake runner (a test) is never cached
    path = cache if cache is not None else (MAIN_CI_CACHE if run is gh_gate.run else None)
    stamp = time.time() if clock is None else clock
    if path is not None and (hit := cached_main_ci(path, MAIN_CI_TTL, stamp)) is not None:
        return hit
    with ThreadPoolExecutor(max_workers=1) as pool:
        nightly = pool.submit(nightly_ci, run)  # why: a second wait of its own, read beside the first
        got = main_ci_with(run, now, nightly.result)
    if path is not None and got is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"at": stamp, "ci": got}), encoding="utf-8")
        except OSError:
            pass
    return got


def main_ci_with(run: Run, now: datetime | None, nightly: Callable[[], dict[str, Any] | None]) -> dict[str, Any] | None:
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
        "nightly": nightly(),
    }


# why: nightly.yml has 8 slots a day and cancels 7; 40 runs reach back about 5 days to a run with a verdict
NIGHTLY_LIMIT = 40


def nightly_ci(run: Run = gh_gate.run) -> dict[str, Any] | None:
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
