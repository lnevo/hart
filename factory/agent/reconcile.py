#!/usr/bin/env hart-python
"""Lane HK-L4 of wiki/projects/housekeeping-rest.md: make housekeeping; the map desc says what it closes and when."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import close_rules  # noqa: E402
import events  # noqa: E402
from github_prs import PrListError, pr_list  # noqa: E402
import lane_truth  # noqa: E402
import lanes  # noqa: E402
import unowned  # noqa: E402
import worktrees  # noqa: E402
import worktree_busy  # noqa: E402
from work_state import event_at as when, listed_lane  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
DAYS = 14  # why: the portal's work page looks this far back (factory/status/work.py DAYS)
GH_TIMEOUT = 30
GIT_TIMEOUT = 10
PR_FIELDS = "number,state,headRefName,body"
PR_LIMIT = 1000  # why: GitHub's search returns at most 1000 results
WINDOW_DAYS = 4  # why: about 80 PRs a day, so a window of PRs updated stays well under PR_LIMIT
SOURCE = "reconcile"
PR_LANE = re.compile(r"\AU-(\d+)\Z", re.I)
Run = Callable[..., Any]


@dataclass
class Draft:
    project: str
    lane: str
    branches: list[str] = field(default_factory=list)
    worktree: str = ""
    prs: list[int] = field(default_factory=list)
    eta: str = ""
    eta_given: str = ""
    last: datetime | None = None
    open: bool = False
    blocked: str = ""
    ended: bool = False

    def pr_named(self) -> int | None:
        # why: a one-off lane is named U-<pr> after its PR (unowned.claim)
        named = PR_LANE.match(self.lane) if self.project == unowned.ID else None
        return int(named.group(1)) if named else None

    def row(self) -> lane_truth.Row:
        due = lanes.eta_at(self.eta, self.eta_given) if self.eta else ""
        named = self.pr_named()
        return lane_truth.Row(
            self.project,
            self.lane,
            tuple(self.branches),
            self.worktree,
            (*self.prs, named) if named is not None else tuple(self.prs),
            self.eta,
            datetime.fromisoformat(due) if due else None,
            self.last,
            self.blocked,
        )


@dataclass
class Replay:
    drafts: dict[tuple[str, str], Draft] = field(default_factory=dict)
    by_branch: dict[str, tuple[str, str]] = field(default_factory=dict)
    by_pr: dict[int, tuple[str, str]] = field(default_factory=dict)
    unowned_status: str = ""

    def claimed(self) -> set[str]:
        return {
            place
            for d in self.drafts.values()
            if d.project != unowned.ID
            for place in (*d.branches, d.worktree)
            if place
        }


def event_key(ev: Mapping[str, Any], rp: Replay) -> tuple[str, str] | None:
    project, lane = str(ev.get("project") or ""), str(ev.get("lane") or "")
    if project and events.plain_lane(lane) and not close_rules.event_lane(lane):
        key = project, lane.casefold()
        # why: an owner-decision ask or answer names a free-text lane; it opens none (work_projects.add_event)
        return None if ev.get("kind") in ("ask", "answer") and key not in rp.drafts else key
    if project:
        return None
    branch, pr = str(ev.get("branch") or ""), ev.get("pr")
    if branch in rp.by_branch:
        return rp.by_branch[branch]
    return rp.by_pr.get(pr) if isinstance(pr, int) else None


def starts(ev: Mapping[str, Any]) -> bool:
    kind = ev.get("kind")
    if kind == "lane":
        return ev.get("status") != "queued"  # why: a planned lane waits for its start; no carrier is owed yet
    return kind == "worktree" or (kind == "note" and events.note_starts_lane(dict(ev)))


def blocked_by(ev: Mapping[str, Any], was: str) -> str:
    # why: a worktree start or a new ETA with no blocker means the lane moves again
    kind, blocker = ev.get("kind"), str(ev.get("blocker") or "")
    if kind == "lane":
        return "status blocked" if ev.get("status") == "blocked" else ""
    if kind == "note" and blocker:
        return blocker
    if kind == "worktree" or (kind == "note" and ev.get("eta")):
        return ""
    return was


def add_project(rp: Replay, ev: Mapping[str, Any]) -> None:
    project, status = str(ev.get("project") or ""), str(ev.get("status") or "")
    if project == unowned.ID and status:
        rp.unowned_status = status
    if status == "done":
        for d in rp.drafts.values():
            if d.project == project:
                d.open, d.eta = False, ""


def add_places(rp: Replay, d: Draft, key: tuple[str, str], ev: Mapping[str, Any]) -> None:
    branch, pr = str(ev.get("branch") or ""), ev.get("pr")
    if branch and branch not in d.branches:
        d.branches.append(branch)
        rp.by_branch[branch] = key
    if isinstance(pr, int) and pr not in d.prs:
        d.prs.append(pr)
        rp.by_pr[pr] = key
    d.worktree = str(ev.get("worktree") or (ev.get("topic") if ev.get("kind") == "worktree" else "") or d.worktree)


def add_event(rp: Replay, ev: Mapping[str, Any], at: datetime, prs: Iterable[lane_truth.Pr] | None = None) -> None:
    if ev.get("kind") == "project":
        add_project(rp, ev)
        return
    key = event_key(ev, rp)
    if key is None:
        return
    d = rp.drafts.setdefault(key, Draft(key[0], str(ev.get("lane") or key[1])))
    d.last = at
    add_places(rp, d, key, ev)
    own = lane_truth.row_prs(d.row(), prs) if prs is not None and ev.get("kind") == "note" else None
    if lane_truth.ends(ev, own):
        d.open, d.eta, d.blocked, d.ended = False, "", "", True
        return
    d.blocked = blocked_by(ev, d.blocked)
    if ev.get("kind") == "note" and ev.get("eta"):
        d.eta, d.eta_given = str(ev["eta"]), str(ev["at"])
    if ev.get("kind") == "note" and ev.get("eta_cleared"):
        d.eta = ""
    d.open = starts(ev) or (d.open and ev.get("kind") != "lane")
    d.ended = d.ended and not d.open


def replay(evs: Iterable[Mapping[str, Any]], now: datetime, prs: Iterable[lane_truth.Pr] | None = None) -> Replay:
    rp, prs = Replay(), None if prs is None else list(prs)
    timed = [(at, ev) for ev in evs if (at := when(ev)) is not None and now - at <= timedelta(days=DAYS)]
    for at, ev in sorted(timed, key=lambda t: t[0]):
        add_event(rp, ev, at, prs)
    return rp


@dataclass(frozen=True)
class Write:
    kind: str
    text: str
    fields: tuple[tuple[str, Any], ...]


@dataclass
class Plan:
    github: bool
    writes: list[Write] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    stale_rows: int = 0
    passed_etas: int = 0
    carriers: list[str] = field(default_factory=list)


def eta_passed(row: lane_truth.Row, now: datetime) -> bool:
    return row.eta_at is not None and now - row.eta_at > lane_truth.ETA_GRACE


def unowned_carriers(
    rp: Replay, prs: Iterable[lane_truth.Pr], trees: Iterable[lane_truth.Tree], now: datetime
) -> list[str]:
    prs = list(prs)
    claimed = rp.claimed() | {pr.branch for pr in prs if pr.lane is not None and pr.lane[0] != unowned.ID}
    found = [
        f"PR #{pr.number} open" + (" with no Lane line" if pr.lane is None else "")
        for pr in prs
        if pr.state == "OPEN" and unowned.agent_branch(pr.branch) and pr.branch not in claimed
    ]
    return found + [
        why
        for t in trees
        if unowned.agent_branch(t.branch)
        and t.branch not in claimed
        and t.folder not in claimed
        and (why := lane_truth.tree_carrier(t, now))
    ]


def plan(
    evs: Iterable[Mapping[str, Any]],
    prs: list[lane_truth.Pr] | None,
    trees: list[lane_truth.Tree],
    now: datetime,
) -> Plan:
    if prs is None:
        return Plan(False, lines=["GitHub not read: nothing closed"])
    rp, out = replay(evs, now, prs), Plan(True)
    for d in rp.drafts.values():
        # why: the dependabot lane opens and ends by its own weekly rule (close_rules.dependabot)
        if d.open and d.project != close_rules.DEPENDABOT_ID:
            add_row(out, d.row(), prs, trees, now)
        elif not d.open:
            add_one_off(out, d, prs, trees, now)
    out.carriers += unowned_carriers(rp, prs, trees, now)
    status = "running" if out.carriers else "done"
    if (status == "running") != (rp.unowned_status == "running"):
        text = f"{len(out.carriers)} unowned lane(s) carried" if out.carriers else "the last unowned lane closed"
        out.writes.append(Write("project", text, (("project", unowned.ID), ("status", status), ("source", SOURCE))))
        out.lines.append(f"unowned project {status}: {text}")
    return out


def verdict(
    row: lane_truth.Row, prs: list[lane_truth.Pr], trees: list[lane_truth.Tree], now: datetime
) -> lane_truth.Verdict:
    return lane_truth.judge(
        row, lane_truth.Truth(now, True, lane_truth.row_prs(row, prs), lane_truth.row_tree(row, trees))
    )


def close_row(out: Plan, row: lane_truth.Row, v: lane_truth.Verdict, now: datetime) -> None:
    out.stale_rows += 1
    out.passed_etas += eta_passed(row, now)
    fields = (
        ("project", row.project),
        ("lane", row.lane),
        ("status", v.state),
        ("pr", v.pr),
        ("branch", row.branches[-1] if row.branches else None),
        ("source", SOURCE),
    )
    out.writes.append(Write("lane", v.reason, fields))
    out.lines.append(f"closed {row.project} {row.lane} ({v.state}): {v.reason}")


def add_one_off(out: Plan, d: Draft, prs: list[lane_truth.Pr], trees: list[lane_truth.Tree], now: datetime) -> None:
    # why: a /lane review logs notes with no worktree, so the row never opened; work.py shows it queued (U-1993)
    n = d.pr_named()
    if n is None and d.eta and not d.ended and (found := misfiled_merge(d.row(), prs)) is not None:
        close_row(out, d.row(), found, now)
        return
    if n is None or d.ended or not any(pr.number == n and pr.state in ("MERGED", "CLOSED") for pr in prs):
        return
    row = d.row()
    v = verdict(row, prs, trees, now)
    if v.closes:
        close_row(out, row, v, now)


def misfiled_merge(row: lane_truth.Row, prs: list[lane_truth.Pr]) -> lane_truth.Verdict | None:
    # why: an ETA noted under the wrong project (often unowned) never matches its PR's Lane line; a note-only row
    # (no worktree, no branch) whose lane id names a merged PR of another project ends with that PR
    if row.worktree or row.branches:
        return None
    same = [pr for pr in prs if pr.lane is not None and pr.lane[1].casefold() == row.lane.casefold()]
    if any(pr.state == "OPEN" for pr in same):
        return None
    merged = [pr for pr in same if pr.state == "MERGED" and pr.lane is not None and pr.lane[0] != row.project]
    if not merged or merged[-1].lane is None:
        return None
    last = merged[-1]
    return lane_truth.Verdict(lane_truth.MERGED, f"PR #{last.number} merged under {last.lane[0]}", pr=last.number)


def add_row(
    out: Plan, row: lane_truth.Row, prs: list[lane_truth.Pr], trees: list[lane_truth.Tree], now: datetime
) -> None:
    v = verdict(row, prs, trees, now)
    if not v.closes and (found := misfiled_merge(row, prs)) is not None:
        v = found
    if v.closes:
        close_row(out, row, v, now)
        return
    if row.project == unowned.ID:
        out.carriers.append(f"{row.lane}: {v.reason}")
    if v.clear_eta:
        out.passed_etas += 1
        text = f"ETA {row.eta} cleared: over {lane_truth.hours(lane_truth.ETA_GRACE)} past, session gone"
        cleared = (("project", row.project), ("lane", row.lane), ("eta_cleared", row.eta), ("source", SOURCE))
        out.writes.append(Write("note", text, cleared))
        out.lines.append(f"cleared {row.project} {row.lane}: {text}")


def apply(p: Plan, folder: Path | None = None) -> list[str]:
    problems = []
    for w in p.writes:
        try:
            events.append(w.kind, w.text, folder=folder, **{k: v for k, v in w.fields if v is not None})
        except (OSError, ValueError) as err:
            problems.append(f"not written ({w.kind} {w.text}): {err}")
    return problems


def pr_reads(today: date) -> list[list[str]]:
    # why: a row stays open DAYS back, so the PRs read must reach as far; each window stays under the search cap
    reads = [["--state", "open"]]
    start = today - timedelta(days=DAYS)
    while start <= today:
        end = min(start + timedelta(days=WINDOW_DAYS - 1), today)
        reads.append(["--state", "all", "--search", f"updated:{start.isoformat()}..{end.isoformat()}"])
        start = end + timedelta(days=1)
    return reads


def read_prs(timeout: float, run: Run = subprocess.run, today: date | None = None) -> list[lane_truth.Pr] | None:
    found: dict[int, lane_truth.Pr] = {}
    for read in pr_reads(today or datetime.now().astimezone().date()):
        try:
            data = pr_list(*read, "--limit", str(PR_LIMIT), fields=PR_FIELDS, cwd=ROOT, timeout=timeout, run=run)
        except PrListError:
            return None
        # why: a full page means PRs were cut off, and a row whose PR is missing would close as done, not merged
        if len(data) >= PR_LIMIT:
            return None
        for pr in data:
            if isinstance(pr, dict) and isinstance(pr.get("number"), int):
                named = listed_lane(pr)
                found[pr["number"]] = lane_truth.Pr(
                    pr["number"], str(pr.get("state") or ""), str(pr.get("headRefName") or ""), named
                )
    return list(found.values())


def git_count(path: str) -> int | None:
    try:
        done = subprocess.run(
            ["git", "-C", path, "rev-list", "--count", "origin/main..HEAD"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
        return int(done.stdout.strip()) if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def born(path: str) -> datetime | None:
    try:
        st = (Path(path) / ".git").stat()
    except OSError:
        return None
    return datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime), timezone.utc)


def session_folders() -> list[str]:
    found = []
    for f in lanes.sessions_dir().glob("*.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid, cwd = int(data["pid"]), str(data.get("cwd") or "")
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if cwd and lanes.alive(pid):
            found.append(cwd)
    return found


def read_trees() -> list[lane_truth.Tree]:
    busy, sessions = worktree_busy.Busy.scan(), session_folders()
    out = []
    for t in worktrees.worktrees(cwd=ROOT)[1:]:
        # why: a rebase or cherry-pick stop leaves HEAD detached; the row still matches the tree by folder
        if not os.path.isdir(t.path):
            continue
        out.append(
            lane_truth.Tree(
                os.path.basename(t.path.rstrip("/")),
                t.branch or "",
                git_count(t.path),
                worktrees.is_dirty(t.path),
                worktrees.lock_held(t),
                busy.why(t.path) is not None,
                any(worktree_busy.at_or_under(s, t.path) for s in sessions),
                born(t.path),
            )
        )
    return out


def detach(argv: list[str], log: Path, popen: Run | None = None) -> int:
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("w", encoding="utf-8") as out:
            out.write(f"reconcile started {datetime.now().astimezone().isoformat(timespec='seconds')}\n")
            out.flush()
            # why: its own session, so a caller whose process group is killed on return leaves it running
            (popen or subprocess.Popen)(
                [sys.executable, str(Path(__file__).resolve()), *argv],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
    except OSError as err:
        print(f"reconcile: not started in the background ({err}); run make housekeeping", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Close lane rows, ETAs and the unowned project from ground truth.")
    ap.add_argument("--dry-run", action="store_true", help="print the counts and what would be written; write nothing")
    ap.add_argument("--json", action="store_true", help="with --dry-run, the counts as one JSON object")
    ap.add_argument("--gh-timeout", type=float, default=GH_TIMEOUT, help="seconds for each gh call")
    ap.add_argument("--detach", metavar="LOG", type=Path, help="run in the background, output to LOG; return at once")
    args = ap.parse_args(argv)
    if args.detach:
        flags = [f for f, on in (("--dry-run", args.dry_run), ("--json", args.json)) if on]
        return detach([*flags, "--gh-timeout", str(args.gh_timeout)], args.detach)
    now = events.now()
    prs = read_prs(args.gh_timeout)
    try:
        trees = read_trees()
    except worktrees.GitCommandError as err:
        print(f"reconcile: worktrees not read ({err}): nothing closed", file=sys.stderr)
        return 1
    evs = list(events.read((now - timedelta(days=DAYS)).date()))
    p = plan(evs, prs, trees, now)
    counts = {
        "github": p.github,
        "stale_rows": p.stale_rows if p.github else None,
        "passed_etas": p.passed_etas if p.github else None,
    }
    if args.dry_run and args.json:
        print(json.dumps(counts))
        return 0
    if args.dry_run:
        print("\n".join(f"would be {line}" for line in p.lines))
        print("\n".join(f"unowned carrier: {why}" for why in p.carriers))
        shown = {k: ("unknown" if v is None else v) for k, v in counts.items() if k != "github"}
        print(" ".join(f"{k}={v}" for k, v in shown.items()))
        return 0
    problems = apply(p)
    for line in p.lines:
        print(line)
    for problem in problems:
        print(f"reconcile: {problem}", file=sys.stderr)
    print(f"reconcile ended {datetime.now().astimezone().isoformat(timespec='seconds')}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
