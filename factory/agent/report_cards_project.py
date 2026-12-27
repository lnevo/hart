"""The project card and the lean counts of the nightly report cards: wiki/report-cards.md"""

from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import hartlib.root

hartlib.root.use("factory/agent", "factory/audit", "factory/status", "factory/repo", "factory")

import check_action_pins  # noqa: E402
import decisions  # noqa: E402
import events  # noqa: E402
import github_prs  # noqa: E402
import job_record  # noqa: E402
import session_registry  # noqa: E402
import ship_locks  # noqa: E402
from owner_notify import LIVE_WORK  # noqa: E402
from report_cards_code import MeasureError, Measures, Tree, gather, run  # noqa: E402

WINDOW = timedelta(days=7)
LEFTOVER_AFTER = timedelta(hours=24)
SWEEP_BUDGET = "480"  # why: seconds; run() stops a command at 600
UNPROMPTED_AFTER = timedelta(hours=1)
PAGE_CAP = 1000  # why: GitHub gives at most this many results of one search, with no error past it
RED = ("failure", "timed_out", "startup_failure")
CODEQL_HIGH = ("critical", "high", "error")
CODE_FILES = [f"*.{end}" for end in ("py", "sh", "mk", "js", "yml", "toml")]
FACTORY = ("factory/", ".claude/hooks/")
RAILROAD = ("jmri/", "cats/", "ops/", "tools/", "www/")


class CheckRun(NamedTuple):
    pull_request: bool
    branch: str
    conclusion: str  # why: empty while the run is pending; it then counts only as a newer push
    attempt: int
    created: datetime
    minutes: float
    ended: datetime


def when(raw: str) -> datetime:
    got = datetime.fromisoformat(raw)
    return got if got.tzinfo else got.replace(tzinfo=UTC)


def check_run(raw: Mapping[str, Any]) -> CheckRun:
    ended = when(raw["updated_at"])
    done = raw["status"] == "completed"
    minutes = (ended - when(raw["run_started_at"])).total_seconds() / 60 if done else 0.0
    return CheckRun(
        raw["event"] == "pull_request",
        raw["head_branch"] or "",
        (done and raw["conclusion"]) or "",
        raw["run_attempt"],
        when(raw["created_at"]),
        minutes,
        ended,
    )


def check_runs(repo: Path, now: datetime) -> list[CheckRun]:
    got = []
    for back in range(WINDOW.days + 1):
        day = (now.astimezone(UTC) - timedelta(days=back)).date().isoformat()
        url = f"repos/{{owner}}/{{repo}}/actions/workflows/check.yml/runs?created={day}&per_page=100"
        out = run(["gh", "api", "--paginate", url, "--jq", "{total_count, workflow_runs}"], repo)
        pages = [json.loads(page) for page in out.splitlines()]
        rows = {r["id"]: r for page in pages for r in page["workflow_runs"]}
        total = max(page["total_count"] for page in pages)
        if total > PAGE_CAP or len(rows) < total:
            raise MeasureError(f"{len(rows)} of {total} check runs read for {day}")
        got += [check_run(r) for r in rows.values()]
    return [r for r in got if r.created >= now - WINDOW]


def was_red(one: CheckRun, runs: list[CheckRun]) -> bool:
    # why: a failed guard cancels its run, so a cancelled run counts as failed unless a newer push replaced it
    if one.conclusion == "cancelled":
        return not any(r.branch == one.branch and one.created < r.created <= one.ended for r in runs)
    return one.conclusion in RED or (one.conclusion == "success" and one.attempt > 1)


def fail_share(prs: list[CheckRun]) -> Measures:
    red = sum(was_red(r, prs) for r in prs)
    decided = red + sum(r.conclusion == "success" and r.attempt == 1 for r in prs)
    return {"ci_runs_decided": decided, "ci_fail_share": red / decided} if decided else {}


def green_minutes(runs: list[CheckRun], name: str) -> Measures:
    green = [r.minutes for r in runs if r.conclusion == "success"]
    return {name: statistics.median(green)} if green else {}


def ci_measures(repo: Path, now: datetime) -> Measures:
    runs = check_runs(repo, now)
    prs = [r for r in runs if r.pull_request]
    return {
        **fail_share(prs),
        **green_minutes(runs, "ci_median_green_minutes"),
        **green_minutes(prs, "pr_only_median_green_minutes"),
    }


def subjects(tree: Tree, now: datetime, *which: str) -> list[str]:
    since = f"--since={(now - WINDOW).isoformat()}"
    return run(["git", "log", since, "--format=%s", *which, tree.commit], tree.repo).splitlines()


def reverts(tree: Tree, now: datetime) -> Measures:
    merges = len(subjects(tree, now, "--first-parent", "--merges"))
    if not merges:
        raise MeasureError("no merge in the window")
    undone = sum(s.startswith("Revert ") for s in subjects(tree, now, "--no-merges"))
    return {"merges": merges, "reverts_per_100_merges": 100 * undone / merges}


def open_alerts(repo: Path, kind: str, jq: str) -> list[str]:
    url = f"repos/{{owner}}/{{repo}}/{kind}/alerts?state=open&per_page=100"
    return run(["gh", "api", "--paginate", url, "--jq", f".[] | {jq}"], repo).split()


def codeql_alerts(repo: Path) -> Measures:
    levels = open_alerts(repo, "code-scanning", '(.rule.security_severity_level // .rule.severity // "unknown")')
    high = sum(level in CODEQL_HIGH for level in levels)
    return {"codeql_high_alerts": high, "codeql_other_alerts": len(levels) - high}


def actions_unpinned(root: Path) -> Measures:
    files = run(["git", "ls-files", "--", ".github/workflows/*"], root).splitlines()
    if not files:
        raise MeasureError("no workflow file")
    texts = [(root / rel).read_text(encoding="utf-8") for rel in files]
    return {"actions_unpinned": sum(len(check_action_pins.unpinned(text)) for text in texts)}


def check_verdict(root: Path, name: str, cmd: list[str], finding: str) -> Measures:
    # why: a crash ends in 1 and a check without its PDF reader in 0; neither is a finding or a clean result
    done = subprocess.run([sys.executable, *cmd], cwd=root, capture_output=True, text=True, timeout=600, check=False)
    out = done.stdout + done.stderr
    if done.returncode and re.search(finding, out, re.M):
        return {name: 1}
    if done.returncode or "PDFs skipped" in out:
        raise MeasureError(f"{name}: the check did not read everything (exit {done.returncode})")
    return {name: 0}


def main_checkout(repo: Path) -> tuple[Path, set[str]]:
    listed = run(["git", "worktree", "list", "--porcelain"], repo).splitlines()
    paths = [os.path.realpath(line.removeprefix("worktree ")) for line in listed if line.startswith("worktree ")]
    return Path(paths[0]), set(paths[1:])


def is_leftover(entry: Mapping[str, Any], now: datetime) -> bool:
    if entry["reason"] in LIVE_WORK:
        return False
    since = entry["since"]
    old = bool(since) and now - when(since) > LEFTOVER_AFTER
    return entry["action"] == "kept" or (entry["action"] == "waiting" and old)


def worktree_leftovers(repo: Path, now: datetime) -> Measures:
    _, trees = main_checkout(repo)
    sweep = [sys.executable, "factory/ship.py", "sweep", "--dry-run", "--json", "--budget", SWEEP_BUDGET]
    report = json.loads(run(sweep, repo))
    if report["complete"] is not True:
        raise MeasureError("the sweep did not read every worktree")
    named = {os.path.realpath(e["path"]) for e in report["entries"]} | {t for t in trees if ship_locks.held(t)}
    return {"worktree_leftovers": sum(is_leftover(e, now) for e in report["entries"]) + len(trees - named)}


def need_events() -> None:
    folder = events.events_dir()
    if not folder.is_dir() or not any(folder.glob("*.jsonl")):
        raise MeasureError("no event log on this computer")


def prs_since(repo: Path, start: datetime, now: datetime) -> list[dict[str, Any]]:
    found = {}
    for term in github_prs.searches(start, now):
        cmd = ["gh", "pr", "list", "--state", "all", "--search", term, "--limit", str(PAGE_CAP)]
        rows = json.loads(run([*cmd, "--json", job_record.GH_FIELDS], repo))
        if not isinstance(rows, list) or len(rows) >= PAGE_CAP:
            raise MeasureError(f"no list, or a full one, of the pull requests for {term}")
        found.update({r["number"]: r for r in rows})
    return list(found.values())


def job_counts(repo: Path, now: datetime) -> Measures:
    rows, bad = job_record.read_all()
    if not rows and not bad:
        raise MeasureError("no job records on this computer")
    live = session_registry.running_sessions(strict=True)
    if bad or live is None:
        raise MeasureError(f"{len(bad)} job records not read" if bad else "the running sessions were not read")
    begun = [job_record.local(j["started"]) for j in rows if j["state"] in job_record.OPEN]
    jobs = job_record.with_prs(rows, prs_since(repo, min(begun, default=now), now))
    trees = job_record.worktrees(repo)
    late = [j for j in jobs if j["state"] == "running" and not j["blocked_on"] and job_record.local(j["due"]) < now]
    lost = [j for j in jobs if job_record.condition(j, live, trees, now) == "lost"]
    return {"lost_jobs": len(lost), "late_jobs": len(late)}


def questions_unprompted(now: datetime) -> Measures:
    need_events()
    place = decisions.shown_file("any").parent
    if not place.is_dir():
        raise MeasureError("no record of shown questions on this computer")
    seen = {word for file in place.iterdir() for word in file.read_text(encoding="utf-8").split()}
    # why: the event files are named by local date
    late = [q for q in decisions.recent_questions(now.astimezone()) if now - when(q["at"]) > UNPROMPTED_AFTER]
    return {"questions_unprompted": sum(q["id"] not in seen for q in late)}


def project_measures(tree: Tree, _rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    now = datetime.now(UTC)
    repo, root = tree.repo, tree.checkout  # why: gh and this computer's own state need the real checkout
    text_check = ["factory/audit/check_public_text.py"]
    host_check = ["-m", "unittest", "factory/audit/tests/test_private_hosts.py"]
    return gather(
        {
            "ci_runs": lambda: ci_measures(repo, now),
            "reverts_per_100_merges": lambda: reverts(tree, now),
            "dependabot_open_alerts": lambda: {
                "dependabot_open_alerts": len(open_alerts(repo, "dependabot", ".number"))
            },
            "secret_scanning_open_alerts": lambda: {
                "secret_scanning_open_alerts": len(open_alerts(repo, "secret-scanning", ".number"))
            },
            "codeql_alerts": lambda: codeql_alerts(repo),
            "actions_unpinned": lambda: actions_unpinned(root),
            "private_text_fails": lambda: check_verdict(root, "private_text_fails", text_check, r"^FAIL "),
            "private_hosts_fails": lambda: check_verdict(
                root, "private_hosts_fails", host_check, r"^FAILED \(failures=\d+\)"
            ),
            "worktree_leftovers": lambda: worktree_leftovers(repo, now),
            "job_counts": lambda: job_counts(repo, now),
            "questions_unprompted": lambda: questions_unprompted(now),
        }
    )


def line_shares(tree: Tree) -> Measures:
    counts = {"factory": 0, "tests": 0, "railroad": 0}
    for row in run(["git", "grep", "-c", "", tree.commit, "--", *CODE_FILES], tree.repo).splitlines():
        path, _, lines = row.removeprefix(f"{tree.commit}:").rpartition(":")
        if path.startswith(FACTORY):
            counts["tests" if "/tests/" in path else "factory"] += int(lines)
        elif path.startswith(RAILROAD) and "/tests/" not in path:
            counts["railroad"] += int(lines)
    return {
        "factory_lines": counts["factory"],
        "factory_test_lines": counts["tests"],
        "railroad_lines": counts["railroad"],
        "factory_lines_per_railroad_line": counts["factory"] / counts["railroad"],
        "test_lines_per_code_line": counts["tests"] / counts["factory"],
    }


def ci_minutes(repo: Path, now: datetime) -> Measures:
    runs = [r for r in check_runs(repo, now) if r.conclusion]
    if not runs:
        raise MeasureError("no check run in the window")
    return {"ci_minutes_7_days": sum(r.minutes for r in runs)}


def hours_to_merge(repo: Path, now: datetime) -> Measures:
    search = f"merged:>={(now - WINDOW).isoformat(timespec='seconds')}"
    cmd = ["gh", "pr", "list", "--state", "merged", "--base", "main", "--search", search]
    rows = json.loads(run([*cmd, "--limit", str(PAGE_CAP), "--json", "createdAt,mergedAt"], repo))
    if not 0 < len(rows) < PAGE_CAP:
        raise MeasureError(f"{len(rows)} merged pull requests listed")
    hours = [(when(r["mergedAt"]) - when(r["createdAt"])).total_seconds() / 3600 for r in rows]
    return {"median_hours_to_merge": statistics.median(hours)}


def factory_only_share(tree: Tree, now: datetime) -> Measures:
    since = f"--since={(now - WINDOW).isoformat()}"
    log = ["git", "-c", "core.quotePath=false", "log", "-m", "--first-parent", "--merges", since]
    cmd = [*log, "--no-renames", "--name-only", "--format=%x00"]
    merges = [part.split("\n") for part in run([*cmd, tree.commit], tree.repo).split("\0")[1:]]
    if not merges:
        raise MeasureError("no merge in the window")
    paths = [[p for p in part if p] for part in merges]
    return {
        "factory_only_merge_share": sum(bool(p) and all(x.startswith(FACTORY) for x in p) for p in paths) / len(paths)
    }


def lean_counts(tree: Tree, _rubric: Mapping[str, Any]) -> tuple[Measures, dict[str, Any]]:
    now = datetime.now(UTC)
    return gather(
        {
            "line_shares": lambda: line_shares(tree),
            "ci_minutes_7_days": lambda: ci_minutes(tree.repo, now),
            "median_hours_to_merge": lambda: hours_to_merge(tree.repo, now),
            "factory_only_merge_share": lambda: factory_only_share(tree, now),
        }
    )
