from __future__ import annotations

import re
import sys
from datetime import datetime
from types import ModuleType
from typing import Any

import close_rules
import events
import lane_truth
from lane_table import LANE_SUFFIX, first_sentence, lane_states, lane_what, lane_whats, multi_id, plain, state_kind
import lead_context
import summary
import unowned
from work_github import local
import work_model
from work_model import PROJECTS, Lane, Project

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


TRUNK = ("main", "master")


def lane_branches(
    evs: list[dict[str, Any]], prs: list[dict[str, Any]], pages: dict[str, str]
) -> dict[str, tuple[str, str]]:
    branch_lane: dict[str, tuple[str, str]] = {}
    project_work: dict[str, tuple[str, str]] = {}  # why: make wt PROJECT= with no LANE= is project work, no lane row
    # why: trunk is shared by many lanes (a reconcile event names it); a lane id finds its own branch
    for ev in (e for e in evs if e.get("branch") not in TRUNK):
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


def lane_in(p: Project, lid: str) -> Lane:
    for ln in p.lanes:
        if ln.id == lid:
            return ln
    ln = Lane(lid)
    p.lanes.append(ln)
    return ln


def portal_lane_event(ln: Lane, ev: dict[str, Any]) -> None:
    ln.status = ev.get("status") or ("running" if ev["kind"] == "worktree" else ln.status)
    if ln.status != "blocked":
        ln.blocker = ""  # why: a lane that moves on is no longer waiting
    if ev["kind"] == "lane" or not ln.text:  # why: a worktree event's text is only a fallback
        ln.text = ev.get("text", ln.text)
    if ev.get("branch") not in TRUNK:  # why: a reconcile event names trunk; it is no lane's branch
        ln.branch = ev.get("branch", ln.branch)


def apply_lane_note(ln: Lane, ev: dict[str, Any], own: list[lane_truth.Pr] | None = None) -> None:
    if "eta" in ev or lane_truth.clears_eta(ev):  # why: reconcile.py clears a passed ETA whose session is gone
        ln.eta, ln.eta_at = ev.get("eta", ""), eta_time(ev["eta"], ev["at"]) if ev.get("eta") else ""
        ln.eta_cleared = lane_truth.clears_eta(ev)
    ln.blocker = ev.get("blocker", "") if "blocker" in ev else ln.blocker
    if ev.get("blocker"):
        ln.status = "blocked"
    elif ln.status == "queued" and events.note_starts_lane(ev):
        ln.status = "running"  # why: as work_state.lane_states; a workflow agent's worktree logs no make wt event
    if lane_truth.ends(ev, own):
        ln.status, ln.blocker = "merged", ""
    elif "blocker" not in ev and "source" not in ev and ln.status == "blocked":  # why: eta.py's ETA note
        ln.status, ln.blocker = "running", ""


def apply_lane_prs(ln: Lane, found: list[dict[str, Any]]) -> bool:
    branch_prs = sorted(found, key=lambda x: x["number"])
    if branch_prs and not ln.started:
        ln.started = min(local(pr.get("createdAt")) for pr in branch_prs)
        ln.text = ln.text or branch_prs[-1].get("title", "")
    for pr in branch_prs:
        if pr["number"] not in ln.prs:
            ln.prs.append(pr["number"])
        if pr["state"] == "MERGED":
            ln.updated = max(ln.updated, local(pr.get("mergedAt")))
    is_open = any(pr["state"] == "OPEN" for pr in branch_prs)
    if ln.status in ("blocked", "failed") or (ln.status == "done" and not is_open):
        return is_open  # why: a sweep logs "removed <worktree>" as done while the lane's PR still waits for review
    if is_open:
        ln.status = "review"  # why: one PR still waits, whatever the others did
    elif any(pr["state"] == "MERGED" for pr in branch_prs):
        if ln.status == "running" and ln.branch and all(pr.get("headRefName") != ln.branch for pr in branch_prs):
            return is_open  # why: a worktree started after the lane's last merge; its branch has no PR yet
        ln.status = "merged"
    return is_open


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
        self.event_prs: dict[tuple[str, str], set[int]] = {}  # why: as work_state.lane_states; ln.prs fills later
        self._named: dict[int, tuple[str, str] | None] = {}
        self.homes: dict[str, tuple[str, str]] | None = None
        self._index: tuple[dict[tuple[str, str], set[int]], dict[int, set[int]]] | None = None

    def named(self, pr: dict[str, Any]) -> tuple[str, str] | None:
        # why: lane_of reads the PR body with regexes; gh_own asked it again for every PR on every lane note
        if id(pr) not in self._named:
            self._named[id(pr)] = lane_of(pr)
        return self._named[id(pr)]

    def near(self, key: tuple[str, str], numbers: set[int]) -> list[dict[str, Any]]:
        # why: only the PRs gh_own can keep (its lane by name or branch, or a logged number), in self.prs order
        if self._index is None:
            by_lane: dict[tuple[str, str], set[int]] = {}
            by_number: dict[int, set[int]] = {}
            for i, pr in enumerate(self.prs):
                by_number.setdefault(pr["number"], set()).add(i)
                named = self.named(pr) if pr.get("state") in ("OPEN", "MERGED") else None
                for k in (named, self.branch_lane.get(str(pr.get("headRefName") or ""))):
                    if k is not None:
                        by_lane.setdefault((k[0], k[1].casefold()), set()).add(i)
            self._index = by_lane, by_number
        by_lane, by_number = self._index
        hits = set(by_lane.get((key[0], key[1].casefold()), ()))
        for n in numbers:
            hits |= by_number.get(n, set())
        return [self.prs[i] for i in sorted(hits)]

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
        if self.homes is None:  # why: lane id -> its project, for a note naming a lane whose branch it does not carry
            self.homes = {k[1]: k for k in self.branch_lane.values() if k[0] != unowned.ID}
        if took := unowned.moved(ev, by_branch, self.pr_branch, self.branch_lane, self.homes):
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
        if ev["kind"] in ("ask", "answer") and own[1] and all(ln.id != own[1] for ln in p.lanes):
            return  # why: an owner-decision ask or answer names a free-text lane; it opens none
        if not own[1]:
            if ev["kind"] == "note" and "eta" in ev:
                p.eta, p.eta_at = ev["eta"], eta_time(ev["eta"], ev["at"])
            return
        self.lane_event(p, ev, own)

    def project_event(self, p: Project, ev: dict[str, Any], pid: str) -> None:
        if ev.get("status") == "done":
            p.ended = ev["at"]
        if ev.get("status") and pid_status_from_events(self.pages, self.archived, pid):
            p.status = "done" if ev["status"] == "done" else "running"

    def lane_event(self, p: Project, ev: dict[str, Any], own: tuple[str, str]) -> None:
        ln = lane_in(p, own[1])
        ln.started = ln.started or ev["at"]
        ln.updated = ev["at"]
        # why: the first description logged is kept for a lane the page has no row for
        if ev.get("what") and (p.id, ln.id) not in self.logged:
            self.logged[(p.id, ln.id)] = first_sentence(plain(str(ev["what"])))
        if ev["kind"] in ("lane", "worktree"):
            portal_lane_event(ln, ev)
        logged = self.event_prs.setdefault((p.id, ln.id), set())
        logged.update([ev["pr"]] if isinstance(ev.get("pr"), int) else [])
        if ev["kind"] == "note":
            apply_lane_note(
                ln, ev, lane_truth.gh_own(self.near(own, logged), own, self.branch_lane, logged, self.named)
            )
        if ev["kind"] == "merge" and not ev.get("lane_open"):  # why: as work_state.lane_states; land.py's merge ends it
            ln.status, ln.blocker = "merged", ""

    def add_prs(self) -> dict[str, set[str]]:
        by_branch: dict[str, list[dict[str, Any]]] = {}
        for pr in self.prs:
            by_branch.setdefault(pr.get("headRefName", ""), []).append(pr)
        open_pr: dict[str, set[str]] = {}  # why: close_rules.close keeps a lane whose PR is still open
        lane_prs: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for branch, key in self.branch_lane.items():
            lane_prs.setdefault(key, []).extend(by_branch.get(branch, []))
        for (pid, lid), found in lane_prs.items():
            if lid and apply_lane_prs(lane_in(self.project(pid), lid), found):
                open_pr.setdefault(pid, set()).add(lid)
        return open_pr

    def finish(self, open_pr: dict[str, set[str]], now: datetime) -> list[Project]:
        # why: a lane only a build note started ends by reconcile.py's lane event (lane_truth.judge), not at its ETA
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
