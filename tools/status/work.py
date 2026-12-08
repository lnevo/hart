#!/usr/bin/env python3
"""The work page's data (ADR-040 amendment of 2026-11-30): projects, lanes, PRs, merges, deploys, host load and hook blocks, from logs.

Nothing here is typed by a coordinator. Sources:
  the event log         tools/agent/events.py (~/.cache/hart/events/*.jsonl)
  GitHub                one `gh pr list` call: open and recent PRs, their branches and merges
  wiki/projects/*.md    on origin/main: each project's title, Status line and Coordinator line
  hook blocks           ~/.cache/hart/hooks/blocks.jsonl

A branch belongs to a project lane when a `worktree` or `lane` event named them (make wt PROJECT= LANE=); its PRs follow.
A lane's state is its latest `lane` event, moved on by its PRs: an open PR is review, a merged one merged.

Usage: python3 tools/status/work.py OUT.json [--no-sample]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any
from collections.abc import Callable, Iterable, Mapping

CODE = Path(__file__).resolve().parents[2]
REPO = Path(
    os.environ.get("HART_REPO") or CODE
)  # the checkout git runs in; build.py sets it when it runs origin/main's code
sys.path.insert(0, str(CODE / "tools" / "agent"))
import close_rules
import decisions
import events
import summary

SCHEMA = 1
REF = os.environ.get("HART_STATUS_REF") or "origin/main"  # why: make status-preview reads a merge of branches
DAYS = 14  # how far back the page looks
SAMPLE_HOURS = 24  # host load chart
BLOCKS_SHOWN = 30
EVENTS_SHOWN = 200
SAMPLES_SHOWN = 720  # per project page: thinned evenly when the project ran longer than 12 hours
HOOK_BLOCKS = Path.home() / ".cache" / "hart" / "hooks" / "blocks.jsonl"
PR_FIELDS = "number,title,state,headRefName,createdAt,mergedAt,closedAt,url,isDraft,body,statusCheckRollup,headRefOid"
MERGED_NOTE = re.compile(r"merged #\d+", re.I)
GITHUB_NOTICE = "portal-github:{date}"  # why: owner_notify raises it once a day; work_check reads whether it was raised
Run = Callable[..., Any]
_LANES: list[ModuleType | None] = []


def lanes_module() -> ModuleType | None:
    # why: a tree an older build.py extracted lacks tools/ops and hartlib; that is no lane status, not a failed build
    if not _LANES:
        try:
            import lanes
        except (ImportError, SystemExit) as err:  # why: lanes.py exits when tools/hartlib/src is not above it
            print(f"work.py: lane status not read, tools/agent/lanes.py did not load: {err}", file=sys.stderr)
            _LANES.append(None)
        else:
            _LANES.append(lanes)
    return _LANES[0]


@dataclass
class Lane:
    id: str
    status: str = "queued"
    what: str = ""
    text: str = ""
    branch: str = ""
    prs: list[int] = field(default_factory=list)
    eta: str = ""
    eta_at: str = ""  # the ETA as a full time: its next HH:MM after the note that gave it
    blocker: str = ""
    started: str = ""
    updated: str = ""


@dataclass
class Project:
    id: str
    title: str
    status: str  # running | done | proposed, from the wiki Status line, else from project events
    page: str  # the wiki page's path in the repo
    coordinator: str = ""
    claims: list[str] = field(default_factory=list)  # the page's Claimed: lines, as written
    goal: str = ""
    questions: list[str] = field(default_factory=list)
    started: str = ""
    ended: str = ""
    lanes: list[Lane] = field(default_factory=list)
    eta: str = ""  # the project's own ETA (a note with no lane); the page shows it while it is ahead
    eta_at: str = ""
    waits: str = ""
    timeline: list[dict[str, Any]] = field(default_factory=list)
    samples: list[dict[str, Any]] = field(
        default_factory=list
    )  # host load over the project's span, at most SAMPLES_SHOWN


# ---- wiki pages ----


def wiki_status(text: str) -> tuple[str, str, str]:
    """(title, status, coordinator) of a wiki/projects page; status is running, done or the Status word itself."""
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), "")
    m = re.search(r"^Status:\s*(\w+)", text, re.M)
    word = m.group(1).lower() if m else ""
    status = {"active": "running", "done": "done"}.get(word, word)
    c = re.search(r"^Coordinator:\s*(.+)$", text, re.M)
    return title, status, (c.group(1).strip() if c else "")


LANES_HEAD = re.compile(r"\|\s*Lane\s*\|")
WHAT_COLUMNS = ("what", "work")  # why: scores-uplift's Lanes table names the column Work
CELL = re.compile(r"(?<!\\)\|")
WHAT_CHARS = 140
LANE_SUFFIX = re.compile(r"\A(.*?\d+)[a-z][\w-]*\Z")  # why: P-L3b-docs, a part with a name, has no row


def plain(md: str) -> str:
    md = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", md)
    return re.sub(r"\s+", " ", md.replace("`", "").replace("**", "").replace("\\|", "|")).strip()


def first_sentence(text: str, limit: int = WHAT_CHARS) -> str:
    m = re.match(r".+?(?<!\be\.g)(?<!\bi\.e)[.!?](?=\s|\Z)", text)
    out = (m.group(0) if m else text).strip()
    if len(out) <= limit:
        return out
    cut = out[:limit] if out[limit] == " " else out[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-( ") + "…"


def what_column(head: str) -> int:
    names = [plain(c).lower() for c in CELL.split(head.strip("|"))]
    return next((names.index(n) for n in WHAT_COLUMNS if n in names), 0)


def lane_whats(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    col = 0
    for line in (raw.strip() for raw in text.splitlines()):
        if LANES_HEAD.match(line):
            col = what_column(line)
            continue
        if not col:
            continue
        if not line.startswith("|"):
            col = 0
            continue
        cells = CELL.split(line.strip("|"))
        if len(cells) <= col or set(cells[0].strip()) <= set("-: "):
            continue
        lid = plain(cells[0])
        if lid and lid not in out:
            out[lid] = first_sentence(plain(cells[col]))
    return out


def lane_what(whats: dict[str, str], lid: str) -> str:
    if lid in whats:
        return whats[lid]
    m = LANE_SUFFIX.match(lid)
    return whats.get(m.group(1), "") if m else ""


PROJECTS = "wiki/projects/"
ARCHIVED = "archive/history/wiki/projects/"


def wiki_pages(run: Run = subprocess.run, folder: str = PROJECTS, only: set[str] | None = None) -> dict[str, str]:
    """{slug: page text} for <folder>*.md on origin/main (the `only` slugs if given); {} when git cannot answer."""
    try:
        return read_pages(run, folder, only)
    except (OSError, subprocess.SubprocessError):
        return {}


def read_pages(run: Run = subprocess.run, folder: str = PROJECTS, only: set[str] | None = None) -> dict[str, str]:
    names = run(
        ["git", "-C", str(REPO), "ls-tree", "--name-only", REF, folder],
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    ).stdout.split()
    out = {}
    for name in names:
        if name.endswith(".md") and (only is None or Path(name).stem in only):
            out[Path(name).stem] = run(
                ["git", "-C", str(REPO), "show", f"{REF}:{name}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=20,
            ).stdout
    return out


# ---- GitHub ----


def pull_requests(run: Run = subprocess.run) -> list[dict[str, Any]] | None:
    """Open and recent PRs, newest first; None when gh fails (the page then says GitHub was not read, and the
    reason goes to stderr, which cron keeps in its log)."""
    try:
        out = run(
            ["gh", "pr", "list", "--repo", "lnevo/hart", "--state", "all", "--limit", "100", "--json", PR_FIELDS],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
            cwd=str(REPO),
        ).stdout
        prs = json.loads(out)
        return prs if isinstance(prs, list) else None
    except subprocess.CalledProcessError as e:
        print(f"work: gh pr list exit {e.returncode}: {(e.stderr or '').strip()[:300]}", file=sys.stderr)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        print(f"work: gh pr list failed: {e}", file=sys.stderr)
    return None


def local(ts: str | None) -> str:
    """A GitHub UTC time as local ISO with offset; '' for none."""
    if not ts:
        return ""
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().isoformat(timespec="seconds")


# why: a cancelled, skipped or neutral run says nothing about main; the last pass or fail does.
NO_VERDICT = frozenset({"cancelled", "skipped", "neutral"})


def main_ci(run: Run = subprocess.run, now: datetime | None = None) -> dict[str, Any] | None:
    """Main's last push runs of check.yml and today's commits on origin/main; None when GitHub cannot answer."""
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
            cwd=str(REPO),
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
                ["git", "-C", str(REPO), "rev-list", "--count", f"--since={midnight.isoformat()}", "origin/main"],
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
            cwd=str(REPO),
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


# ---- projects and lanes ----


def build_projects(
    evs: list[dict[str, Any]],
    prs: list[dict[str, Any]],
    pages: dict[str, str],
    since: date,
    archived: dict[str, str] | None = None,
    coordinators: list[dict[str, Any]] | None = None,
) -> list[Project]:
    """Every project with an event since `since`, plus every page whose Status is active; an archived page is done."""
    archived = archived or {}
    branch_lane: dict[str, tuple[str, str]] = {}
    project_work: dict[str, tuple[str, str]] = {}  # why: make wt PROJECT= with no LANE= is project work, no lane row
    for ev in evs:
        if ev["kind"] in ("worktree", "lane") and ev.get("project") and ev.get("branch"):
            if ev.get("lane"):
                branch_lane[ev["branch"]] = (ev["project"], ev["lane"])
            else:
                project_work[ev["branch"]] = (ev["project"], "")
    for pr in prs:
        named = pr_lane(pr)
        if named and named[0] in pages and not close_rules.event_lane(named[1]):
            branch_lane.setdefault(pr.get("headRefName", ""), named)
    for branch, key in project_work.items():
        branch_lane.setdefault(branch, key)
    by_branch: dict[str, list[dict[str, Any]]] = {}
    for pr in prs:
        by_branch.setdefault(pr.get("headRefName", ""), []).append(pr)
    pr_branch = {pr["number"]: pr.get("headRefName", "") for pr in prs}

    projects: dict[str, Project] = {}
    logged: dict[tuple[str, str], str] = {}

    def project(pid: str) -> Project:
        if pid not in projects:
            if pid not in pages and pid in archived:
                title = wiki_status(archived[pid])[0]
                projects[pid] = Project(pid, title or pid, "done", f"{ARCHIVED}{pid}.md")
                return projects[pid]
            text = pages.get(pid, "")
            title, status, coord = wiki_status(text)
            lanes = lanes_module()
            taken = lanes.coordinator(pid, text, [*evs, *(coordinators or [])]) if lanes is not None else None
            if taken is not None and taken.source == "event":
                coord = f"{taken.name}, since {taken.since:%Y-%m-%d %H:%M}"
            claims = [m.strip() for m in re.findall(r"^Claimed:\s*(.+)$", text, re.M)]
            projects[pid] = Project(
                pid,
                title or pid,
                status or "running",
                f"{PROJECTS}{pid}.md",
                coord,
                claims,
                summary.page_goal(text),
                summary.owner_questions(text),
            )
        return projects[pid]

    def lane(p: Project, lid: str) -> Lane:
        for ln in p.lanes:
            if ln.id == lid:
                return ln
        ln = Lane(lid)
        p.lanes.append(ln)
        return ln

    def owner(ev: dict[str, Any]) -> tuple[str, str] | None:
        """(project, lane) an event belongs to: named in it, or through its branch or PR."""
        branch = ev.get("branch") or pr_branch.get(ev.get("pr", -1), "")
        by_branch = branch_lane.get(branch)
        if ev.get("project"):  # no lane named: the branch's lane (make wt PROJECT= without LANE: its topic)
            branch_lane_id = by_branch[1] if by_branch is not None and by_branch[0] == ev["project"] else ""
            lid = ev.get("lane") or branch_lane_id
            return ev["project"], "" if close_rules.event_lane(lid) else lid
        return by_branch

    for ev in evs:
        own = owner(ev)
        if not own:
            continue
        p = project(own[0])
        p.timeline.append(ev)
        p.started = p.started or ev["at"]
        if ev["kind"] == "project":
            if ev.get("status") == "done":
                p.ended = ev["at"]
            if ev.get("status") and pid_status_from_events(pages, archived, own[0]):
                p.status = "done" if ev["status"] == "done" else "running"
        if not own[1]:
            if ev["kind"] == "note" and "eta" in ev:
                p.eta, p.eta_at = ev["eta"], eta_at(ev["eta"], ev["at"])
            continue
        ln = lane(p, own[1])
        ln.started = ln.started or ev["at"]
        ln.updated = ev["at"]
        if ev.get("what") and (p.id, ln.id) not in logged:  # why: the first description logged wins over the page row
            logged[(p.id, ln.id)] = first_sentence(plain(str(ev["what"])))
        if ev["kind"] in ("lane", "worktree"):
            ln.status = ev.get("status") or ("running" if ev["kind"] == "worktree" else ln.status)
            if ln.status != "blocked":
                ln.blocker = ""  # a lane that moves on is no longer waiting
            if ev["kind"] == "lane" or not ln.text:  # why: a worktree event's text is only a fallback
                ln.text = ev.get("text", ln.text)
            ln.branch = ev.get("branch", ln.branch)
        if ev["kind"] == "note":
            if "eta" in ev:
                ln.eta, ln.eta_at = ev["eta"], eta_at(ev["eta"], ev["at"])
            ln.blocker = ev.get("blocker", "") if "blocker" in ev else ln.blocker
            if ev.get("blocker"):
                ln.status = "blocked"
            if MERGED_NOTE.match(ev.get("text", "")):
                ln.status, ln.blocker = "merged", ""
            elif "blocker" not in ev and "source" not in ev and ln.status == "blocked":  # why: eta.py's ETA note
                ln.status, ln.blocker = "running", ""

    open_pr: dict[str, set[str]] = {}  # why: close_rules.close keeps a lane whose PR is still open
    lane_prs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for branch, key in branch_lane.items():
        lane_prs.setdefault(key, []).extend(by_branch.get(branch, []))
    for (pid, lid), found in lane_prs.items():
        if not lid:
            continue
        ln = lane(project(pid), lid)
        branch_prs = sorted(found, key=lambda x: x["number"])
        if branch_prs and not ln.started:
            ln.started = min(local(pr.get("createdAt")) for pr in branch_prs)
            ln.text = ln.text or branch_prs[-1].get("title", "")
        for pr in branch_prs:
            if pr["number"] not in ln.prs:
                ln.prs.append(pr["number"])
            if pr["state"] == "MERGED":
                ln.updated = max(ln.updated, local(pr.get("mergedAt")))
        if any(pr["state"] == "OPEN" for pr in branch_prs):
            open_pr.setdefault(pid, set()).add(lid)
        if ln.status in ("blocked", "failed", "done"):
            continue
        if any(pr["state"] == "OPEN" for pr in branch_prs):
            ln.status = "review"  # one PR still waits, whatever the others did
        elif any(pr["state"] == "MERGED" for pr in branch_prs):
            ln.status = "merged"

    for pid, text in pages.items():
        if wiki_status(text)[1] == "running":
            project(pid)
    for p in projects.values():
        close_rules.close(p, open_pr.get(p.id, set()))
        if not p.lanes and p.status != "done":
            page = pages.get(p.id, "")
            p.waits = close_rules.waits_on(page, summary.owner_questions(page))
        whats = lane_whats(pages.get(p.id) or archived.get(p.id, ""))
        for ln in p.lanes:
            ln.what = logged.get((p.id, ln.id)) or lane_what(whats, ln.id)
        p.timeline.sort(key=lambda e: e["at"])
        p.lanes.sort(key=lambda ln: ln.started or "~")
    return sorted(
        projects.values(), key=lambda p: (p.status != "running", -(ms(p.timeline[-1]["at"]) if p.timeline else 0))
    )


def pr_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    if pr.get("state") not in ("OPEN", "MERGED"):
        return None
    lanes = lanes_module()
    return lanes.pr_lane(pr) if lanes is not None else None


def old_head(text: str, head: str) -> bool:
    m = re.search(r"\b([0-9a-f]{12})\b", text)
    return bool(m and head and not head.startswith(m.group(1)))


def lands_stopped(evs: list[dict[str, Any]], prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    still_open = {pr["number"]: pr for pr in prs if pr["state"] == "OPEN"}
    last: dict[int, dict[str, Any]] = {}
    for ev in evs:
        if ev["kind"] in ("land", "merge") and ev.get("pr") in still_open:
            last[ev["pr"]] = ev
    return [
        {"pr": n, "at": ev["at"], "text": ev.get("text", ""), "url": still_open[n]["url"]}
        for n, ev in sorted(last.items())
        if ev["kind"] == "land" and not old_head(ev.get("text", ""), still_open[n].get("headRefOid", ""))
    ]


def pid_status_from_events(pages: dict[str, str], archived: dict[str, str], pid: str) -> bool:
    """Project events set the status only for a project with no wiki Status line of its own and no archived page."""
    return not wiki_status(pages.get(pid, ""))[1] and (pid in pages or pid not in archived)


def eta_at(eta: str, given: str) -> str:
    """An ETA as a local ISO time, read at `given` (the note's time): lanes.eta_at, the one ETA reader; '' when it is
    no time or lanes.py did not load."""
    lanes = lanes_module()
    return str(lanes.eta_at(eta, given)) if lanes is not None else ""


def ms(ts: str) -> float:
    return datetime.fromisoformat(ts).timestamp()


# ---- host load ----


def sample(run: Run = subprocess.run, minute: int | None = None) -> dict[str, Any]:
    """This Mac's load and Claude counts, and every 5 minutes the Windows box's (an ssh round trip)."""
    load = os.getloadavg()[0]
    ps = run(["ps", "-axo", "comm"], capture_output=True, text=True, timeout=10).stdout.split("\n")
    out: dict[str, Any] = {
        "mac_load1": round(load, 2),
        "mac_cpus": os.cpu_count(),
        "sessions": sum(1 for c in ps if c.strip() == "claude"),
    }
    tasks = Path(os.environ.get("CLAUDE_TASKS_ROOT") or f"/private/tmp/claude-{os.getuid()}")
    cutoff = datetime.now().timestamp() - 180
    try:
        out["subagents"] = sum(1 for f in tasks.glob("*/*/tasks/a*.output") if f.stat().st_mtime >= cutoff)
    except OSError:
        out["subagents"] = None
    if (minute if minute is not None else datetime.now().minute) % 5 == 0:
        out.update(win_load(run))
    return out


def win_load(run: Run) -> dict[str, Any]:
    env = run(
        ["bash", "-c", 'source tools/env/load_env.sh && echo "$HART_WIN_SSH ${HART_WIN_SSH_PORT:-2222}"'],
        capture_output=True,
        text=True,
        cwd=str(REPO),
        timeout=10,
    ).stdout.split()
    if len(env) != 2:
        return {}
    try:
        got = (
            run(
                [
                    "ssh",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "ConnectTimeout=8",
                    "-o",
                    "LogLevel=ERROR",
                    "-p",
                    env[1],
                    env[0],
                    "wsl.exe -d Ubuntu-24.04 -- bash -s",
                ],
                input='cut -d" " -f1 /proc/loadavg; nproc; ls -d ~/wt/*/ 2>/dev/null | wc -l\n',
                capture_output=True,
                text=True,
                timeout=30,
            )
            .stdout.replace("\r", " ")
            .split()
        )
        return {"win_load1": float(got[0]), "win_cpus": int(got[1]), "win_remote_runs": int(got[2])}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {}


# ---- hook blocks ----


def hook_blocks(path: Path = HOOK_BLOCKS, since: datetime | None = None) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                b = json.loads(line)
            except ValueError:
                continue
            if isinstance(b, dict) and b.get("at") and (since is None or ms(b["at"]) >= since.timestamp()):
                out.append({"at": b["at"], "hook": b.get("hook", ""), "rule": b.get("rule", "")})
    return out[-BLOCKS_SHOWN:][::-1]


# ---- the whole file ----


def project_samples(p: Project, samples: list[dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """The samples from the project's first event to its end (now while it runs), thinned to SAMPLES_SHOWN."""
    if not p.timeline:
        return []
    a = ms(p.timeline[0]["at"])
    z = now.timestamp() if p.status == "running" or not p.timeline else ms(p.ended or p.timeline[-1]["at"])
    inside = [s for s in samples if a <= ms(s["at"]) <= z]
    step = -(-len(inside) // SAMPLES_SHOWN) or 1
    return inside[::step]


def batch_lane(projects: list[Project], prs: list[dict[str, Any]], now: datetime) -> None:
    b = close_rules.dependabot(prs, now)
    p = next((x for x in projects if x.id == close_rules.DEPENDABOT_ID), None)
    if p is None and not b.prs:  # why: with no Dependabot PR open and no batch run logged there is nothing to show
        return
    if p is None:
        p = Project(close_rules.DEPENDABOT_ID, close_rules.DEPENDABOT_TITLE, "running", close_rules.DEPENDABOT_PAGE)
        projects.append(p)
    p.title, p.page, p.goal = close_rules.DEPENDABOT_TITLE, close_rules.DEPENDABOT_PAGE, close_rules.DEPENDABOT_WHAT
    if b.prs:  # why: an open Dependabot PR runs the batch; with none the project keeps the status its events gave
        p.status = "running"
    ln = next((x for x in p.lanes if x.id == close_rules.DEPENDABOT_LANE), None)
    if ln is None:
        ln = Lane(close_rules.DEPENDABOT_LANE)
        p.lanes.append(ln)
    ln.what = close_rules.DEPENDABOT_WHAT
    ln.prs = sorted({*ln.prs, *b.prs})
    if not b.prs and ln.status in ("running", "remote", "review", "ci"):
        ln.status, ln.eta, ln.eta_at = "done", "", ""  # why: no Dependabot PR left open is a landed batch
    elif ln.status not in ("running", "remote", "review", "ci", "blocked"):
        ln.status, ln.eta, ln.eta_at = "queued", b.eta, b.eta_at
    elif not ln.eta_at:  # why: a batch with no ETA note of its own ends by the next one
        ln.eta, ln.eta_at = b.eta, b.eta_at
    if not b.prs and all(x.status in ("merged", "done") for x in p.lanes):  # why: work_check.FINISHED
        p.status = "done"
    close_rules.close(p)  # why: build_projects closed the projects before this lane was set


def notice_delivered(ev: Mapping[str, Any]) -> bool:
    return ev.get("kind") == "notice" and (ev.get("github") == "sent" or ev.get("portal") == "shown")


def github_notice(evs: Iterable[dict[str, Any]], now: datetime) -> str:
    key = GITHUB_NOTICE.format(date=now.date().isoformat())
    return key if any(e.get("key") == key and notice_delivered(e) for e in evs) else ""


def build(
    evs: list[dict[str, Any]],
    prs: list[dict[str, Any]] | None,
    pages: dict[str, str],
    blocks: list[dict[str, Any]],
    now: datetime,
    main: dict[str, Any] | None = None,
    archived: dict[str, str] | None = None,
    name_check: decisions.NameCheck | None = None,
    asked: list[dict[str, Any]] | None = None,
    coordinators: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    since = (now - timedelta(days=DAYS)).date()
    check = name_check or decisions.name_check()
    # why: `asked` covers decisions.LOOKBACK_DAYS, so a decision stays listed as long as make answer takes it
    waiting = decisions.waiting(evs if asked is None else asked, check)
    # why: project timelines and the feed show an ask's text too, so they get the decisions list's public-text check
    evs = [e for e in evs if not (e["kind"] == "ask" and decisions.ask_problem(e, check))]
    sample_from = (
        now - timedelta(hours=SAMPLE_HOURS)
    ).timestamp()  # compared as times: offsets differ across a DST change
    prs_ok = prs is not None
    prs = prs or []
    deploys = [e for e in evs if e["kind"] == "deploy"]
    samples = [e for e in evs if e["kind"] == "sample"]
    projects = build_projects([e for e in evs if e["kind"] != "sample"], prs, pages, since, archived, coordinators)
    batch_lane(projects, prs, now)
    for p in projects:
        p.samples = project_samples(p, samples, now)
    owned = {n for p in projects for ln in p.lanes for n in ln.prs}
    today = now.date().isoformat()
    merged = [
        {
            "number": p["number"],
            "title": p["title"],
            "branch": p["headRefName"],
            "at": local(p["mergedAt"]),
            "url": p["url"],
        }
        for p in prs
        if p["state"] == "MERGED" and local(p["mergedAt"])[:10] >= since.isoformat()
    ]
    return {
        "schema": SCHEMA,
        "built": now.isoformat(timespec="seconds"),
        "github": prs_ok,
        "github_notice": github_notice(evs, now),  # why: read from every event since DAYS, not the shown window
        "projects": [asdict(p) for p in projects],
        "open_prs": [
            {
                "number": p["number"],
                "title": p["title"],
                "branch": p["headRefName"],
                "draft": p.get("isDraft", False),
                "checks": summary.checks_state(p.get("statusCheckRollup")),
                "warned": summary.checks_warned(p.get("statusCheckRollup")),
                "at": local(p["createdAt"]),
                "url": p["url"],
            }
            for p in prs
            if p["state"] == "OPEN"
        ],
        "unowned": [pr["number"] for pr in prs if pr["state"] == "OPEN" and pr["number"] not in owned],
        "merged": sorted(merged, key=lambda m: m["at"], reverse=True),
        "merged_today": sum(1 for m in merged if m["at"][:10] == today),
        "deploys": deploys[-30:][::-1],
        "last_deploy": {
            h: next((d for d in reversed(deploys) if h in str(d.get("host", "")).split("+")), None)
            for h in ("pi", "win", "website")
        },
        "samples": [e for e in samples if ms(e["at"]) >= sample_from],
        "blocks": blocks,
        "main": main,
        "lands_stopped": lands_stopped(evs, prs),
        "decisions": waiting,
        "events": [e for e in evs if e["kind"] != "sample"][-EVENTS_SHOWN:][::-1],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the status portal's work data (ADR-040 amendment of 2026-11-30).")
    ap.add_argument("out")
    ap.add_argument("--no-sample", action="store_true", help="do not take and log a host-load sample")
    args = ap.parse_args(argv)
    now = events.now()
    if not args.no_sample:
        try:
            events.append("sample", **sample())
        except OSError as e:
            print(f"work: sample not written: {e}", file=sys.stderr)
    since = (now - timedelta(days=DAYS)).date()
    evs, pages = list(events.read(since)), wiki_pages()
    archived = wiki_pages(folder=ARCHIVED, only={str(e["project"]) for e in evs if e.get("project")} - set(pages))
    ask_since = (now - timedelta(days=decisions.LOOKBACK_DAYS)).date()
    asked = [e for e in events.read(ask_since) if e["kind"] in ("ask", "answer")]
    data = build(
        evs, pull_requests(), pages, hook_blocks(since=now - timedelta(days=1)), now, main_ci(now=now), archived,
        asked=asked,
        coordinators=list(events.read(date.min, kinds=("coordinator",))),  # why: a takeover holds at any age
    )  # fmt: skip
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
