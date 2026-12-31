"""The portal's lanes from the job records and GitHub (wiki/projects/rerail.md, W3b step 2)."""

from __future__ import annotations

import functools
import subprocess
import sys
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

hartlib.root.use("factory/repo", "factory/agent", root=hartlib.root.find_root(__file__))  # why: build copy
import close_rules
import job_record
from job_record import ENDED, OPEN, Job, condition, link, local
from lane_table import lane_states, lane_whats, multi_id, state_kind
import proposed
import session_registry
import sessions
import unowned
from work_model import DAYS, Lane, Project
from work_projects import ProjectBuilder

OTHER = "Other"
GOAL = "Jobs and PRs that name no project page."
Pr = dict[str, Any]
Key = tuple[str, str]


@dataclass(frozen=True)
class Jobs:
    rows: list[Job]
    live: Collection[str] | None = None
    places: Collection[str] = ()
    names: Mapping[str, str] = field(default_factory=dict)


def read(repo: Path) -> Jobs:
    rows, bad = job_record.read_all()
    for name in bad:
        print(f"work: bad job record skipped: {name}", file=sys.stderr)
    try:
        live, places = session_registry.running_sessions(), job_record.worktrees(repo)
        return Jobs(rows, live, places, sessions.names())
    except (OSError, subprocess.SubprocessError) as err:
        print(f"work: lost jobs not looked for: {err}", file=sys.stderr)
        return Jobs(rows)


@dataclass
class Group:
    name: str
    jobs: list[Job] = field(default_factory=list)
    prs: list[Pr] = field(default_factory=list)

    @property
    def branches(self) -> set[str]:
        return {j["branch"] for j in self.jobs if j["branch"]} | {str(p.get("headRefName") or "") for p in self.prs}


def fork(pr: Pr) -> bool:
    return bool(pr.get("isCrossRepository"))


def in_time(pr: Pr, job: Job) -> bool:
    # why: a branch name is used again
    made = local(pr["createdAt"])
    return local(job["started"]) <= made and (not job["ended"] or made <= local(job["ended"]))


def grouped(rows: list[Job], prs: list[Pr], known: Collection[str]) -> dict[Key, Group]:
    """The jobs and PRs of each lane, by project and lane whatever the capitals; one that names no lane, by its branch."""
    out: dict[Key, Group] = {}
    holder: dict[int, Key] = {}
    on_branch: dict[str, list[tuple[Key, Job]]] = {}
    named = {p["number"]: ("", "") if fork(p) else job_record.pr_lane(p) for p in prs}
    spelled = {p.casefold(): p for p in [*(j["project"] for j in rows if j["project"]), *known]}

    def key_of(named_lane: Key, loose: str) -> tuple[Key, str]:
        project, lane = spelled.get(named_lane[0].casefold(), ""), named_lane[1]
        if project and lane and not close_rules.event_lane(lane):
            return (project, lane.casefold()), lane
        return (unowned.ID, loose), ""

    for job in sorted(rows, key=lambda j: local(j["started"])):
        lane = (job["project"], job["lane"]) if job["project"] and job["lane"] else named.get(job["pr"]) or ("", "")
        key, name = key_of(lane, link(job["branch"]) or job["id"])
        out.setdefault(key, Group(name)).jobs.append(job)
        if job["pr"]:
            holder[job["pr"]] = key
        on_branch.setdefault(link(job["branch"]), []).insert(0, (key, job))
    for pr in sorted(prs, key=lambda p: (p["state"] == "CLOSED", int(p["number"]))):
        number, branch = pr["number"], str(pr.get("headRefName") or "")
        if branch.startswith(close_rules.DEPENDABOT_BRANCH):
            continue
        alone = f"pr {number}"  # why: no branch name holds a space
        loose = alone if fork(pr) or not branch else link(branch)
        key, name = key_of(named[number], loose)
        if pr["state"] == "CLOSED" and key not in out:
            key, name = (unowned.ID, loose), ""  # why: a closed PR alone does not start a page row
        if key[0] == unowned.ID and not fork(pr) and loose in on_branch:
            its = (k for k, j in on_branch[loose] if in_time(pr, j) and not job_record.names_other(pr, j))
            key = next(its, (unowned.ID, alone))
        key = holder.get(number, key)
        out.setdefault(key, Group(name)).prs.append(pr)
    return out


def fill(ln: Lane, group: Group, jobs: Jobs, now: datetime) -> bool:
    """The lane's facts from its jobs and PRs; whether a PR of it is still open."""
    still = [j for j in group.jobs if j["state"] in OPEN]
    job = still[-1] if still else None
    opened = [p for p in group.prs if p["state"] == "OPEN"]
    in_review = bool(opened) or any(j["pr"] for j in still)
    ln.prs = sorted({p["number"] for p in group.prs} | {j["pr"] for j in group.jobs if j["pr"]})
    last = (job or group.jobs[-1]) if group.jobs else None
    ln.text = str(group.prs[-1].get("title") or "") if group.prs else last["title"] if last else ""
    ln.branch = (last["branch"] if last else "") or str(group.prs[-1].get("headRefName") or "" if group.prs else "")
    who = last["who"] if last else {}
    ln.who = str(who.get("agent") or jobs.names.get(who.get("session", ""), ""))
    begun = [local(t) for t in [*(j["started"] for j in group.jobs), *(p.get("createdAt") for p in group.prs)] if t]
    ln.started = min(begun).isoformat(timespec="seconds") if begun else ""
    if job and job["blocked_on"]:
        ln.status, ln.blocker = "blocked", job["blocked_on"].get("why") or job["blocked_on"]["kind"]
        ln.state = "waiting on you" if job["blocked_on"]["kind"] == "owner" else ""
    elif in_review or job:
        ln.status = "review" if in_review else "running"
        # why: a job of this Mac that names no session does not know whether the lane is alive, when another job does
        told = [j for j in still if j["who"].get("session") or j["who"].get("agent") in job_record.REMOTE] or still
        # why: the lane's open PR may be on another branch, and one live job of several keeps the lane alive
        found = [condition(j | {"pr": j["pr"] or int(in_review)}, jobs.live, jobs.places, now) for j in told]
        ln.blocker = "" if "" in found or not found else found[-1]
    else:
        ln.status = "merged" if "merged" in {str(x["state"]).lower() for x in group.jobs + group.prs} else "done"
    if job:
        due = local(job["due"])
        ln.eta, ln.eta_at = f"{due:%H:%M}", due.isoformat(timespec="seconds")
    ended = [str(j["ended"]) for j in group.jobs if j["state"] in ENDED]
    seen = [str(p.get("mergedAt") or p.get("closedAt") or p.get("updatedAt") or "") for p in group.prs]
    ln.updated = unowned.latest([*(j["updated"] for j in still), *ended, *seen])
    return in_review


def queued(p: Project, text: str) -> None:
    """The page's rows that no job or PR has started, in the page's order."""
    ids = {ln.id.casefold() for ln in p.lanes}
    states = lane_states(text)
    for lid, what in lane_whats(text).items():
        begun = lid.casefold() in ids or any(i.startswith(lid.casefold() + "-") for i in ids)
        if not begun and not multi_id(lid) and state_kind(states.get(lid, "")) == "open":
            p.lanes.append(Lane(lid, what=what))
            p.unstarted -= 1


def recent(jobs: Jobs, prs: list[Pr], now: datetime) -> list[Job]:
    since = now - timedelta(days=DAYS)
    return [
        j
        for j in job_record.with_prs(jobs.rows, prs)
        if j["state"] in OPEN or any(local(t) >= since for t in (j["updated"], j["ended"]) if t)
    ]


def by_page(jobs: Jobs, prs: list[Pr], pages: Mapping[str, str], now: datetime) -> dict[str, list[Lane]]:
    """The lanes of each page for make takeover and lanes.py status; a lane that only closed is not one of them."""
    rows = recent(jobs, prs, now)
    named = proposed.adopt([p for p in prs if p["state"] != "CLOSED"], pages)  # why: a closed PR is no lane's last PR
    out: dict[str, list[Lane]] = {}
    for (pid, loose), group in grouped(rows, named, pages).items():
        ln = Lane(group.name or loose)
        fill(ln, group, jobs, now)
        if ln.status == "review":
            opened = [p for p in group.prs if p["state"] == "OPEN"]
            ln.status = "open" if opened and opened[-1].get("isDraft") else "in review"
        if ln.status != "done":
            out.setdefault(pid, []).append(ln)
    return out


def build_projects(
    evs: list[dict[str, Any]],
    read_prs: list[Pr] | None,
    pages: dict[str, str],
    archived: dict[str, str],
    leads: list[job_record.Lead],
    now: datetime,
    jobs: Jobs,
) -> list[Project]:
    prs = read_prs or []
    rows = recent(jobs, prs, now)
    builder = ProjectBuilder(evs, [p for p in prs if not fork(p)], pages, archived, leads)
    groups = grouped(rows, prs, {*pages, *archived})
    for (pid, _), group in groups.items():
        for branch in group.branches if pid == unowned.ID else ():
            builder.branch_lane.setdefault(branch, (unowned.ID, ""))
    for ev in evs:
        builder.add_event(ev)
    ids = functools.cache(lambda p: {lid.casefold(): lid for lid in lane_whats(pages.get(p) or archived.get(p, ""))})
    open_pr: dict[str, set[str]] = {}
    for (pid, loose), group in groups.items():
        lid = ids(pid).get(loose, group.name) or f"U-{group.prs[0]['number'] if group.prs else loose}"
        ln = Lane(lid)
        if fill(ln, group, jobs, now):
            open_pr.setdefault(pid, set()).add(lid)
        builder.project(pid).lanes.append(ln)
        if not group.prs:
            builder.logged[(pid, lid)] = ln.text
    if unowned.ID in builder.projects:
        other(builder.projects[unowned.ID])
    # why: a name only old events hold is no project once its lanes come from the records
    projects = [p for p in builder.finish(open_pr, now) if p.lanes or p.id in pages or p.id in archived]
    for p in projects:
        if p.status == "running" and read_prs is not None:  # why: with GitHub unread a started row looks unstarted
            queued(p, pages.get(p.id, ""))
    return projects


def other(p: Project) -> None:
    busy = any(ln.status in unowned.OPEN for ln in p.lanes)
    p.title, p.page, p.goal, p.wave, p.status = OTHER, "", GOAL, unowned.ID, "running" if busy else "done"
    p.eta, p.eta_at = "", ""
    p.started = min((ln.started for ln in p.lanes if ln.started), default="")
    p.ended = "" if busy else unowned.latest(ln.updated for ln in p.lanes)
