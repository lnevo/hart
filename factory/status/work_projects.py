from __future__ import annotations

import re
import sys
from datetime import datetime
from types import ModuleType
from typing import Any

import close_rules
import events
from lane_table import LANE_SUFFIX, lane_states, lane_what, lane_whats, multi_id, state_kind
import lead_context
import summary
import unowned
import work_model
from work_model import PROJECTS, Project

_LANES: list[ModuleType | None] = []


def work_state_module() -> ModuleType | None:
    # why: a tree an older build.py extracted lacks factory/repo and hartlib; that is no lane status, not a failed build
    if not _LANES:
        try:
            import work_state
        except (ImportError, SystemExit) as err:  # why: work_state.py exits when tools/hartlib/src is not above it
            print(f"work.py: lane status not read, factory/agent/work_state.py did not load: {err}", file=sys.stderr)
            _LANES.append(None)
        else:
            _LANES.append(work_state)
    return _LANES[0]


def wiki_status(text: str) -> tuple[str, str, str]:
    # why: (title, status, coordinator) of a wiki/projects page; status is running, done or the Status word itself.
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), "")
    m = re.search(r"^Status:\s*(\w+)", text, re.M)
    word = m.group(1).lower() if m else ""
    status = {"active": "running", "done": "done"}.get(word, word)
    c = re.search(r"^(?:Lead|Coordinator):\s*(.+)$", text, re.M)
    return title, status, (c.group(1).strip() if c else "")


def lane_branches(
    evs: list[dict[str, Any]], prs: list[dict[str, Any]], pages: dict[str, str]
) -> dict[str, tuple[str, str]]:
    branch_lane: dict[str, tuple[str, str]] = {}
    project_work: dict[str, tuple[str, str]] = {}  # why: make wt PROJECT= with no LANE= is project work, no lane row
    for ev in evs:
        if ev["kind"] in ("worktree", "lane") and ev.get("project") and ev.get("branch"):
            # why: an old "S1b 2" or "CQ-L1a cq-l1a" (a shell word-split) is project work, as in owner()
            if events.plain_lane(ev.get("lane")) and not close_rules.event_lane(ev["lane"]):
                branch_lane[ev["branch"]] = (ev["project"], ev["lane"])
            else:
                project_work[ev["branch"]] = (ev["project"], "")
        elif ev["kind"] == "worktree" and (slug := close_rules.takeover_project(str(ev.get("branch", "")), pages)):
            # why: the takeover job's make wt names no project; its branch does, so it is that project's work
            project_work.setdefault(ev["branch"], (slug, ""))
    for pr in prs:
        named = lane_of(pr)
        branch = pr.get("headRefName", "")
        takeover = bool(named and close_rules.event_lane(named[1]))
        if named and (named[0] in pages or named[0] == unowned.ID) and not takeover:
            unowned.name_lane(branch_lane, branch, named, pages)
        elif slug := (named[0] if named and takeover and named[0] in pages else ""):
            # why: a Takeover-<stamp> lane has no row of its own; its PR is the project's work
            project_work.setdefault(branch, (slug, ""))
        elif slug := close_rules.takeover_project(branch, pages):
            project_work.setdefault(branch, (slug, ""))
    for branch, key in project_work.items():
        branch_lane.setdefault(branch, key)
    return branch_lane


class ProjectBuilder:
    def __init__(
        self,
        evs: list[dict[str, Any]],
        prs: list[dict[str, Any]],
        pages: dict[str, str],
        archived: dict[str, str],
        coordinators: list[dict[str, Any]],
    ) -> None:
        self.evs, self.prs, self.pages, self.archived, self.coordinators = evs, prs, pages, archived, coordinators
        self.branch_lane = lane_branches(evs, prs, pages)
        self.pr_branch = {pr["number"]: pr.get("headRefName", "") for pr in prs}
        self.projects: dict[str, Project] = {}
        self.logged: dict[tuple[str, str], str] = {}

    def project(self, pid: str) -> Project:
        if pid not in self.projects:
            self.projects[pid] = self.new_project(pid)
        return self.projects[pid]

    def new_project(self, pid: str) -> Project:
        if pid not in self.pages and pid in self.archived:
            title = wiki_status(self.archived[pid])[0]
            return Project(pid, title or pid, "done", f"{work_model.ARCHIVED}{pid}.md")
        text = self.pages.get(pid, "")
        title, status, coord = wiki_status(text)
        state = work_state_module()
        taken = state.coordinator(pid, text, [*self.evs, *self.coordinators]) if state is not None else None
        if taken is not None and taken.source == "event":
            coord = f"{taken.name}, since {taken.since:%Y-%m-%d %H:%M}"
        claims = [m.strip() for m in re.findall(r"^Claimed:\s*(.+)$", text, re.M)]
        return Project(
            pid,
            title or pid,
            status or "running",
            f"{PROJECTS}{pid}.md",
            coord,
            claims,
            summary.page_goal(text),
            summary.owner_questions(text),
        )

    def owner(self, ev: dict[str, Any]) -> tuple[str, str] | None:
        branch = ev.get("branch") or self.pr_branch.get(ev.get("pr", -1), "")
        by_branch = self.branch_lane.get(branch)
        if took := unowned.moved(ev, by_branch, self.pages, self.pr_branch, self.branch_lane):
            return took
        if ev.get("project"):  # why: no lane named: the branch's lane (make wt PROJECT= without LANE: its topic)
            branch_lane_id = by_branch[1] if by_branch is not None and by_branch[0] == ev["project"] else ""
            lid = ev.get("lane") or branch_lane_id
            # why: an old event with lane "S1b 2" (a shell word-split) counts for its project, never as a lane
            return ev["project"], "" if close_rules.event_lane(lid) or not events.plain_lane(lid) else lid
        return by_branch

    def add_event(self, ev: dict[str, Any]) -> None:
        own = self.owner(ev)
        if not own:
            return
        p = self.project(own[0])
        p.timeline.append(ev)
        p.started = p.started or ev["at"]
        lead_context.note_context(p, ev)
        if ev["kind"] == "project":
            self.project_event(p, ev, own[0])
        # why: an event opens and changes no lane (an ask names a free-text one); lanes come from the records and GitHub
        if not own[1] and ev["kind"] == "note" and "eta" in ev:
            p.eta, p.eta_at = ev["eta"], eta_time(ev["eta"], ev["at"])

    def project_event(self, p: Project, ev: dict[str, Any], pid: str) -> None:
        if ev.get("status") == "done":
            p.ended = ev["at"]
        if ev.get("status") and pid_status_from_events(self.pages, self.archived, pid):
            p.status = "done" if ev["status"] == "done" else "running"

    def finish(self, open_pr: dict[str, set[str]], now: datetime) -> list[Project]:
        for pid, text in self.pages.items():
            if wiki_status(text)[1] == "running":
                self.project(pid)
        for p in self.projects.values():
            close_rules.close(p, open_pr.get(p.id, set()))
            if not p.lanes and p.status != "done":
                page = self.pages.get(p.id, "")
                p.waits = close_rules.waits_on(page, summary.owner_questions(page))
            whats = lane_whats(self.pages.get(p.id) or self.archived.get(p.id, ""))
            titles = {int(pr["number"]): str(pr.get("title", "")) for pr in self.prs if "number" in pr}
            for ln in p.lanes:
                # why: the page row wins; a side branch's WHAT= logged on a lane must not replace it
                ln.what = lane_what(whats, ln.id) or self.logged.get((p.id, ln.id), "")
                ln.what = ln.what or next((titles[n] for n in sorted(ln.prs) if titles.get(n)), "")  # why: no row
            started = {ln.id for ln in p.lanes} | {m.group(1) for ln in p.lanes if (m := LANE_SUFFIX.match(ln.id))}
            states = lane_states(self.pages.get(p.id) or self.archived.get(p.id, ""))
            kinds = [
                state_kind(states.get(lid, ""))
                for lid in whats
                if lid not in started and not multi_id(lid) and not any(s.startswith(lid + "-") for s in started)
            ]
            p.unstarted = kinds.count("open") + kinds.count("finished")
            p.page_done = kinds.count("finished")
            p.timeline.sort(key=lambda e: e["at"])
            p.lanes.sort(key=lambda ln: ln.started or "~")
        return sorted(
            self.projects.values(),
            key=lambda p: (p.status != "running", -(ms(p.timeline[-1]["at"]) if p.timeline else 0)),
        )


def lane_of(pr: dict[str, Any]) -> tuple[str, str] | None:
    state = work_state_module()
    return state.listed_lane(pr) if state is not None else None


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
    # why: Project events set the status only for a project with no wiki Status line of its own and no archived page.
    return not wiki_status(pages.get(pid, ""))[1] and (pid in pages or pid not in archived)


def eta_time(eta: str, given: str) -> str:
    # why: An ETA as a local ISO time, read at `given` (the note's time) by work_state.eta_at; '' when it is no time or work_state.py did not load.
    state = work_state_module()
    return str(state.eta_at(eta, given)) if state is not None else ""


def ms(ts: str) -> float:
    return datetime.fromisoformat(ts).timestamp()
