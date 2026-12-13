#!/usr/bin/env hart-python
"""Agent worktrees: one per task under .claude/worktrees/, removed once its PR is merged.

Every agent works in its own worktree, never in the main checkout, so sessions cannot
switch a branch under each other (AGENTS.md, wiki/AGENTS_GIT.md). The main checkout
stays on main for pulls and deploys.

  worktrees.py new <topic> [--agent claude]   create .claude/worktrees/<topic> on
                                              agent/<agent>/<topic> from origin/main
  worktrees.py sweep [--dry-run] [--keep DIR] remove merged worktrees and idle ones with nothing new
  worktrees.py submodules [PATH]              check out CHECK_SUBMODULES and link the mirrors where missing
                                              (factory/check.sh runs it, for worktrees not made by new)

`new` links the gitignored mirrors the website build and the hart-ops tests need
(media/, ops/car-cards/, ops/hart-ops/.venv) from the main checkout, and checks out the
submodules factory/check.sh needs (CHECK_SUBMODULES) at their pinned commits. A submodule that
cannot be fetched is reported and the worktree is still made.

`sweep` removes a worktree only when GitHub lists a merged PR for its branch whose head is the worktree's commit or a
descendant of it (so nothing local is lost), or an ancestor of it whose later commits are all on the default branch
already (extras_on_base), the merge (or that later commit) is at least GRACE old, and it has no changes (a day after a
merge, worktree_rules.rescue saves them first). Its branch goes with it. git refuses a worktree with a submodule out;
the sweep then forces it only when no submodule holds work that exists nowhere else (see submodule_risk). One with
work after the merge, and the ones holding a --keep directory (the caller's) are kept. A detached worktree, or one
with no merged PR of its own, goes once its commit (or its changes: worktree_git.absorbed) is on the default branch
or a remote branch, it is clean, nothing is stopped in it, its branch has no open PR and it sat untouched for
worktree_rules.idle_limit; with no PR ever, an hour after its last use on the default branch (rules.no_pr). Every kept
worktree gets a line: "waiting" when a later sweep removes it unaided, "kept" when it needs a look. The grace period
lets another session finish in a worktree it just merged. Remote branches stay. The same rules apply to the worktrees
of each checked-out submodule (external/model-railroad-skills keeps its own under its .claude/worktrees/), judged by
its own GitHub PRs, with three limits: only agent/* branches are swept (the owner keeps other lines, such as the STS
ones), only worktrees under that submodule's own .claude/worktrees/ are removed (any other merged one is reported
"outside, kept"), and vendor submodules (SKIP_SUBMODULES) are never entered. A submodule's default branch is fetched,
whatever it is called. One whose PR closed unmerged goes once clean, its branch gone from origin and its commit on a
remote; otherwise it is kept for a look (worktree_closed.judge). That rule needs commits beyond the default branch or
the closed head under its commit: a new worktree on main that reuses an old topic name is left to the idle rule. A
live process in a worktree keeps it, except a stale holder a day after the merge (an orphaned http.server, shell or
watcher, ended first), and a merged, clean agent-* worktree goes even while its session's lock is live
(worktree_busy.py). Runs from the merge hook, at session start, after each land and hourly (housekeeping.py).
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
from worktree_rules import (
    Probe,
    idle_limit,
    idle_words,
    merged_by_branch,
    merged_prs,
    nothing_unique_since,
    open_branches,
)
import worktree_rules
import worktree_git
from worktree_git import (
    GitCommandError,
    branch_head,
    commit_time,
    default_branch,
    drop_leftovers,
    extras_on_base,
    git_ok,
    git_run,
    ignored_why,
    inside,
    is_dirty,
    owned,
    submodule_risk,
    under,
)
from worktree_busy import HART_LOCK, RELEASED, Busy, Waiting, agent_lock_released, claude_text
import worktree_closed
from worktree_batch import PrSearch, git_dir, in_progress, warm
import progress_keep
import events
from worktree_events import record_new, record_removed
from worktree_sweep_types import Clock, Rules, Scope, SweepRun, spent
from worktree_submodule import init_submodule
from worktree_mirrors import link_mirrors
import worktree_remove

ROOT = hartlib.root.REPO_ROOT
# Submodules the checks import from: the schematic-maps plugin behind make panels and the Layout Editor tests.
CHECK_SUBMODULES = ("external/model-railroad-skills",)
TOPIC = re.compile(r"[a-z0-9]+([-_][a-z0-9]+)*")
GRACE = timedelta(minutes=30)


@dataclass
class Worktree:
    path: str
    head: str
    branch: str | None  # None when detached
    locked: bool = False
    lock_reason: str = ""  # git's lock text; Claude Code's agent locks name the session's "pid N"
    note: worktree_rules.Note | None = field(default=None, compare=False)


LOCK_PID = re.compile(r"\bpid (\d{1,9})\b")
LOCK_START = re.compile(r"\bstart (\w{3} \w{3} +\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\b")
LOCK_IDLE = timedelta(hours=1)  # a dead session's worktree must also be untouched this long


def pid_running(pid: int) -> bool:
    """Whether a process with this id exists. Anything but a clear "no such process" counts as running, so an
    odd answer keeps the worktree."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (OSError, OverflowError, ValueError):
        return True
    return True


def process_start(pid: int) -> datetime | None:
    """When the process started (local time, as ps prints it), or None when ps cannot say."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
        return datetime.strptime(" ".join(out.stdout.split()), "%a %b %d %H:%M:%S %Y")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def lock_session_gone(reason: str) -> bool:
    """Whether the lock text names a session that has exited: its pid runs no process, or runs one that started
    at another time than the lock records (the pid was reused), read as local time or as UTC. Unparseable text
    never counts as gone."""
    m = LOCK_PID.search(reason)
    if m is None:
        return False
    pid = int(m.group(1))
    if not pid_running(pid):
        return True
    s = LOCK_START.search(reason)
    if s is None:
        return False
    try:
        recorded = datetime.strptime(" ".join(s.group(1).split()), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return False
    started = process_start(pid)
    if started is None:
        return False
    # Claude Code writes the start time in UTC, ps prints local time; either reading of the same moment matches.
    started_utc = started.astimezone(timezone.utc).replace(tzinfo=None)
    return min(abs((t - recorded).total_seconds()) for t in (started, started_utc)) > 2


def idle_since(path: str) -> datetime | None:
    """The latest change time of the worktree's own git files (HEAD, index), or None when unreadable."""
    try:
        gitdir = Path(path) / ".git"
        base = Path(gitdir.read_text().split("gitdir:", 1)[1].strip()) if gitdir.is_file() else gitdir
        stamps = [f.stat().st_mtime for f in (base / "HEAD", base / "index") if f.exists()]
        return datetime.fromtimestamp(max(stamps), timezone.utc) if stamps else None
    except (OSError, IndexError):
        return None


def lock_held(tree: Worktree, now: datetime | None = None) -> bool:
    """Whether the worktree's lock still binds.

    Claude Code locks each agent worktree to its session's pid so the agent can be resumed. Once that session has
    exited the lock no longer binds when nothing in the worktree changed for LOCK_IDLE (a guard for a sweep that
    cannot see the session's process, such as one in another pid namespace). A live session's lock, or one with no
    pid, still binds; make ready's "hart:" lock binds only through the Claude Code text it keeps (claude_text)."""
    if not tree.locked or (tree.lock_reason.startswith(HART_LOCK) and not claude_text(tree.lock_reason)):
        return False
    if not lock_session_gone(tree.lock_reason):
        return True
    last = idle_since(tree.path)
    now = now or datetime.now(timezone.utc)
    return last is None or now - last < LOCK_IDLE


class WorktreeError(ValueError):
    """A worktree cannot be made as asked: a topic that is no branch word, or a folder already there."""


# why: git_cmd.git, run in the repo unless a call names its folder
git = functools.partial(worktree_git.git, cwd=ROOT)


def worktrees(cwd: str | Path | None = None) -> list[Worktree]:
    """Every worktree of the repo; the first is the main checkout."""
    found, cur = [], None
    for line in git("worktree", "list", "--porcelain", cwd=cwd or ROOT).splitlines() + [""]:
        if line.startswith("worktree "):
            cur = Worktree(line[9:], "", None)
        elif cur and line.startswith("HEAD "):
            cur.head = line[5:]
        elif cur and line.startswith("branch refs/heads/"):
            cur.branch = line[len("branch refs/heads/") :]
        elif cur and line.startswith("locked"):
            cur.locked = True
            cur.lock_reason = line[len("locked") :].strip()
        elif not line and cur:
            found.append(cur)
            cur = None
    return found


def last_touched(path: str) -> datetime:
    """When the worktree was last used: its index file's time (checkout, add, status refresh), else the folder's."""
    index = os.path.join(gitdir, "index") if (gitdir := git_dir(path)) else ""
    target = index if index and os.path.exists(index) else path
    return datetime.fromtimestamp(os.path.getmtime(target), timezone.utc)


_ON_BASE: dict[tuple[str, str, str], bool] = {}


def on_base(tree: Worktree, main: str, base: str | None) -> bool:
    """True when the worktree's commit, or each change of its own (worktree_git.absorbed), is on `base` already."""
    key = (main, tree.head, base)
    if base and key not in _ON_BASE:
        _ON_BASE[key] = git_ok("merge-base", "--is-ancestor", tree.head, base, cwd=main)
    return bool(base) and (_ON_BASE[key] or worktree_git.absorbed(*key))  # why: worktree_git.absorbed is cached


_ON_REMOTE: dict[tuple[str, str], bool] = {}


def on_remote(tree: Worktree, main: str) -> bool:
    # why: every commit on a remote-tracking branch (as last fetched) means removing it loses none; unsure is False
    key = (main, tree.head)
    if key not in _ON_REMOTE:
        done = git_run("rev-list", "-n1", tree.head, "--not", "--remotes", cwd=main)
        _ON_REMOTE[key] = bool(tree.head) and done.returncode == 0 and not done.stdout.strip()
    return _ON_REMOTE[key]


def pushed(tree: Worktree, main: str, base: str | None) -> bool:
    return on_base(tree, main, base) or on_remote(tree, main)


def merged_at(
    tree: Worktree, main: str, prs: list[dict] | None = None, base: str | None = None, now: datetime | None = None
) -> datetime | None:
    """When the worktree's work was merged: the latest merged PR for its branch whose head
    is its commit or a descendant of it. A detached worktree counts as merged at its last use
    once its commit is on `base` or a remote branch and it has been idle for idle_limit. None otherwise."""
    if not tree.branch:
        # A missing folder is git's to prune; a stopped operation is someone's work in progress.
        if not os.path.isdir(tree.path) or not pushed(tree, main, base) or in_progress(tree.path):
            return None
        touched = last_touched(tree.path)
        return touched if (now or datetime.now(timezone.utc)) - touched >= idle_limit(tree.path) else None
    prs = owned(main, (merged_prs(tree.branch, main) or []) if prs is None else prs, tree.head)
    times = [
        datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00"))
        for pr in prs
        if pr["headRefOid"] == tree.head or git_ok("merge-base", "--is-ancestor", tree.head, pr["headRefOid"], cwd=main)
    ]
    if not times and base:  # commits after the merged head, each one already on base: counted from the last commit
        times = [
            max(datetime.fromisoformat(pr["mergedAt"].replace("Z", "+00:00")), commit_time(tree.head, main))
            for pr in prs
            if extras_on_base(main, pr["headRefOid"], tree.head, base) == 0
        ]
    return max(times) if times else None


DIRTY = "merged, but has uncommitted or untracked changes"
STRAY = "not a worktree git knows; look at it, then delete it by hand"
# why: a sweep line that starts with one of these left worktrees unlooked-at, so its entries are not the whole count
PARTIAL = ("worktree sweep skipped", "left the submodules", "left the remaining submodules", "left this submodule")


def complete(lines: list[str]) -> bool:
    return not any(line.startswith(PARTIAL) for line in lines)


def plan(
    trees: list[Worktree], rules: Rules, keep: list[str], now: datetime | None = None, home: str | None = None
) -> tuple[list, list]:
    """(to remove, kept with reason) for every worktree but the main checkout. With `home` (the repository's own
    .claude/worktrees/ folder; given for submodules only) a worktree anywhere else is never removed: it may be another
    session's working copy."""
    now = now or datetime.now(timezone.utc)
    remove, kept = [], []
    for tree in trees[1:]:
        when = rules.merged(tree)
        if when is None:
            reason = rules.why_open(tree) if rules.why_open else None
            if reason:
                kept.append((tree, reason))
                tree.note = worktree_rules.Note("open")
            continue  # open work or a fresh worktree
        tree.note = worktree_rules.Note(worktree_rules.note_code(tree.note), when)
        why = merged_verdict(tree, rules, keep, now, home)
        if why:
            kept.append((tree, why))
        else:
            remove.append(tree)
    return remove, kept


def merged_verdict(tree: Worktree, rules: Rules, keep: list[str], now: datetime, home: str | None) -> str | None:
    when = tree.note.since if tree.note and tree.note.since else now  # why: plan sets the merge time first
    code, why = worktree_rules.note_code(tree.note), None
    if home is not None and not under(tree.path, home):
        code, why = "outside", "outside, kept (not under .claude/worktrees/ of its repository)"
    elif lock_held(tree, now) and not (rules.released and rules.released(tree, now - when)):
        code, why = "locked", Waiting("locked")
    elif inside(tree.path, keep):
        code, why = "in-use", Waiting("in use by this session; a later sweep removes it")
    elif now - when < GRACE and not (rules.landed and rules.landed(tree)):
        minutes = int(GRACE.total_seconds() // 60)
        code, why = "grace", Waiting(f"merged under {minutes} minutes ago; a later sweep removes it")
    elif rules.dirty(tree.path):  # why: rules.rescue says None once its changes may be saved and it removed
        why = rules.rescue(tree, now - when) if rules.rescue else DIRTY
        code = "dirty" if why else "rescue"
    elif rules.busy and (held := rules.busy(tree.path, now - when)):  # last: the scan runs once a removal is due
        code, why = "busy", held
    if why is None and rules.ignored and (why := rules.ignored(tree.path)):  # why: the rescue saves no ignored file
        code = "ignored"
    tree.note = worktree_rules.Note(code, when)
    return why


# Submodules the sweep never enters: vendor source (AGENTS.md: external/lcos-bridge is not ours to change).
SKIP_SUBMODULES = ("external/lcos-bridge",)
# In a submodule only the agents' own branches are swept: the owner keeps other lines (the STS ones) even when merged.
SUBMODULE_BRANCH_PREFIX = "agent/"


def submodule_repos(main: str) -> list[str]:
    """The checked-out submodules of the main checkout, as absolute paths. A submodule keeps its own worktrees (the
    plugin's agents work in external/model-railroad-skills/.claude/worktrees/), which a sweep of the parent never
    sees, so each is swept as a repository of its own. Vendor submodules (SKIP_SUBMODULES) are left out."""
    listed = git_run("submodule", "foreach", "--quiet", "--recursive", 'echo "$toplevel/$sm_path"', cwd=main)
    if listed.returncode != 0:
        return []
    found = [p for p in listed.stdout.splitlines() if p and os.path.isdir(p)]
    skipped = {os.path.realpath(os.path.join(main, rel)) for rel in SKIP_SUBMODULES}
    return [p for p in found if os.path.realpath(p) not in skipped]


def sweep(
    dry_run: bool = False,
    keep: list[str] | None = None,
    budget: float | None = None,
    landed: str = "",
    report: list[dict] | None = None,
) -> list[str]:
    """Remove merged worktrees of this repository and of its submodules; return one line per action.

    With `budget` (seconds of removal time only; planning and network time do not count), no removal starts once it
    is spent, and no further submodule is looked at (its fetch and GitHub call are network time). A sweep also starts
    no further submodule once its total time passes budget + SUBMODULE_SLACK: the hook runs the sweep under a hard
    timeout, and a pile of worktrees is better left for the next sweep than cut off mid-delete. Every submodule
    line ends with the submodule's path. A git call that times out in a submodule is reported and the sweep goes on.
    `landed` (--landed BRANCH, from make land once main is green) removes that branch's worktree without the grace
    wait when it is unlocked and its commit is on the default branch; every other rule still keeps it.
    """
    keep = keep or []
    trees = worktrees()
    if not trees:
        return ["worktree sweep skipped: no git worktrees found"]
    main = trees[0].path  # run from the main checkout, which is never removed
    if not shutil.which("gh"):
        return ["worktree sweep skipped: gh is not installed"]
    run = SweepRun(dry_run, keep, budget, Clock(), Busy.scan(), [] if report is None else report)
    lines = sweep_repo(main, trees, run, Scope("main", landed=landed))
    for path, since in worktree_rules.strays(os.path.join(main, ".claude", "worktrees"), [t.path for t in trees]):
        lines.append(f"kept {path} (stray): {STRAY}")
        run.report.append(worktree_rules.entry("kept", path, "", worktree_rules.Note("stray", since), STRAY))
    try:
        subs = submodule_repos(main)
    except subprocess.TimeoutExpired:
        return lines + ["left the submodules for the next sweep: listing them timed out"]
    for sub in subs:
        tag = f" [submodule {os.path.relpath(sub, main)}]"
        if run.out_of_time():
            lines.append(
                f"left the remaining submodules for the next sweep (time budget {budget:g}s; "
                f"make wt-sweep sweeps them now){tag}"
            )
            break
        try:
            home, start = os.path.join(sub, ".claude", "worktrees"), len(run.report)
            scope = Scope(functools.partial(default_branch, sub), home, SUBMODULE_BRANCH_PREFIX)
            lines += [line + tag for line in sweep_repo(sub, worktrees(sub), run, scope)]
            for item in run.report[start:]:
                item["repo"] = os.path.relpath(sub, main)
        except subprocess.TimeoutExpired:
            lines.append(f"left this submodule for the next sweep: a git call timed out{tag}")
        except GitCommandError as err:  # a hung or broken submodule: report it, sweep the others
            lines.append(f"left this submodule for the next sweep: {err}{tag}")
    return lines


def sweep_repo(main: str, trees: list[Worktree], run: SweepRun, scope: Scope) -> list[str]:
    """Sweep one repository whose working folder is `main`. `trees` is `git worktree list`: its first entry is the
    main checkout, never removed (for a submodule whose git folder sits under the parent's .git/modules it is that
    folder, so `main`'s own path is dropped too). A repository with nothing to sweep costs no network call."""
    own = os.path.realpath(main)
    candidates = [
        t
        for t in trees[1:]
        if os.path.realpath(t.path) != own and (scope.prefix is None or (t.branch or "").startswith(scope.prefix))
    ]
    if not candidates:
        return []
    judge = RepoJudge(main, candidates, scope)
    busy = run.busy or Busy.scan()
    remove, kept = plan([Worktree(main, "", None)] + candidates, judge.rules(busy), run.keep, home=scope.home)
    lines = removal_lines(remove, main, run, busy, judge.idle)
    for tree, why in kept:
        action, label, note = "waiting" if isinstance(why, Waiting) else "kept", tree.branch or tree.head[:8], tree.note
        if note is None or note.code == "open":
            note = worktree_rules.Note(judge.codes.get(tree.path, "open"), touched_at(tree.path))
        lines.append(f"{action} {tree.path} ({label}): {why}")
        run.report.append(worktree_rules.entry(action, tree.path, label, note, str(why)))
    return lines


def touched_at(path: str) -> datetime | None:
    try:
        return last_touched(path)
    except OSError:
        return None


class RepoJudge:
    """One repository's worktrees and PRs as a sweep knows them, and its answers to plan's questions (Rules)."""

    def __init__(self, main: str, candidates: list[Worktree], scope: Scope) -> None:
        # why: called only with candidates, so a submodule with nothing to sweep asks git nothing
        branch = scope.branch() if callable(scope.branch) else scope.branch
        search = PrSearch(main, [t.branch for t in candidates])  # why: gh runs while git fetches
        try:
            git("fetch", "-q", "origin", *([branch] if branch else []), cwd=main)
        except GitCommandError:
            pass  # offline: the sweep works from the remote refs as last fetched
        lists, self.base, self.now = search.result(), f"origin/{branch}" if branch else None, datetime.now(timezone.utc)
        self.main, self.landed_branch = main, scope.landed
        self.by_branch = lists.merged if lists else merged_by_branch(main)  # why: no search answer, ask the old way
        if scope.landed and lists:  # why: a just-merged PR may be missing from GitHub's search index for a while
            self.by_branch[scope.landed] = merged_prs(scope.landed, main) or self.by_branch.get(scope.landed, [])
        warm(main, [t.head for t in candidates], self.base, _ON_BASE, _ON_REMOTE)
        self.opened = functools.cache(lambda: open_branches(main))  # why: search lags a new PR
        self.searched_open = lists.opened if lists else frozenset()
        self.closed = functools.cache(lambda: lists.closed if lists else worktree_closed.closed_by_branch(main))
        self.idle: dict[str, str] = {}
        self.verdicts: dict[str, worktree_closed.Verdict] = {}
        self.codes: dict[str, str] = {}
        self.top = scope.home is None  # why: a submodule's changes stay kept; its archive would be untracked there

    def rules(self, busy: Busy) -> Rules:
        rescue = functools.partial(self.rescuable, busy) if self.top else None
        return Rules(self.merged, is_dirty, self.why_open, busy.judge, self.released, self.landed, rescue, ignored_why)

    def rescuable(self, busy: Busy, t: Worktree, merged_for: timedelta) -> str | None:
        if t.path in self.idle:  # why: owner decision 1 covers a worktree its PR merged, not one judged idle
            return DIRTY
        if merged_for < worktree_rules.RESCUE_AFTER:
            return f"{DIRTY}; 24 hours after the merge they are saved to refs/rescue/ and it is removed"
        changed = worktree_rules.last_change(t.path)
        if changed is None or self.now - changed < worktree_rules.RESCUE_IDLE:
            return f"{DIRTY}; not saved and removed while a change is under an hour old"
        held = busy.why(t.path)
        return f"{DIRTY}; not saved and removed while {held}" if held else None

    def coded(self, tree: Worktree, code: str, why: str | None) -> str | None:
        self.codes[tree.path] = code
        return why

    def probe(self, t: Worktree) -> Probe:
        main, base = self.main, self.base
        return Probe(
            lambda: on_base(t, main, base),
            lambda: in_progress(t.path),
            lambda: last_touched(t.path),
            lambda: is_dirty(t.path),
            lambda: on_remote(t, main),
        )

    def merged_prs_of(self, branch: str | None) -> list[dict] | None:
        prs = None if self.by_branch is None else self.by_branch.get(branch or "", [])
        return worktree_rules.unless_open(branch, prs, self.searched_open, self.opened)

    def merged(self, t: Worktree) -> datetime | None:  # with no batch (GitHub refused it) merged_at asks per branch
        main, base = self.main, self.base
        prs = self.merged_prs_of(t.branch)
        when = merged_at(t, main, prs, base=base)
        if when is not None and not t.branch:  # why: no PR merged it, so a live agent lock still binds (released)
            self.idle[t.path] = f"detached, commit on origin, untouched {idle_words(t.path)}"
        probe = self.probe(t)
        if when is None and (when := nothing_unique_since(t.path, t.branch, probe, self.opened, self.now)):
            held = f"nothing beyond {base}" if on_base(t, main, base) else "every commit on a remote branch"
            self.idle[t.path] = f"{held}, untouched {idle_words(t.path)}"
        elif when is None and prs == [] and os.path.isdir(t.path):  # why: a branch with a merged PR is judged above
            verdict = worktree_closed.judge(main, t.branch, t.head, probe, self.closed, self.opened)
            self.verdicts[t.path] = verdict
            if when := verdict.when:
                self.idle[t.path] = verdict.why
        if when is None and t.branch and not self.verdicts.get(t.path, worktree_closed.NONE).why:
            state = worktree_rules.pr_state(t.branch, prs, self.closed(), self.opened())
            self.verdicts[t.path] = verdict = worktree_rules.no_pr(t.path, base, state, probe, self.now)
            if when := verdict.when:
                self.idle[t.path], t.note = verdict.why, worktree_rules.Note(verdict.code)
        return when

    def why_open(self, tree: Worktree) -> str | None:
        main, base = self.main, self.base
        if not os.path.isdir(tree.path):
            return None
        if not tree.branch:
            if not pushed(tree, main, base):
                why = f"detached, with commits on no remote branch (not on {base or 'the default branch'})"
                return self.coded(tree, "unpushed", why)
            if in_progress(tree.path):
                return self.coded(tree, "stopped", "detached, with a rebase, bisect or merge stopped part way")
            why = Waiting(f"detached, its commit is on origin; removed once untouched for {idle_words(tree.path)}")
            return self.coded(tree, "idle", why)
        prs = self.merged_prs_of(tree.branch)
        # Commits after the merge: some merged head is on this worktree's own line of commits (pr_owns). A new
        # worktree that reuses an old topic name starts from main instead, and is plain open work.
        prs = owned(main, (merged_prs(tree.branch, main) or []) if prs is None else prs, tree.head)
        counts = [n for pr in prs if base and (n := extras_on_base(main, pr["headRefOid"], tree.head, base))]
        if counts:
            why = f"its PR is merged, but {min(counts)} commit(s) after the merged head are not on {base}"
            return self.coded(tree, "after-merge", why)
        if any(git_ok("merge-base", "--is-ancestor", pr["headRefOid"], tree.head, cwd=main) for pr in prs):
            return self.coded(
                tree, "after-merge", "its PR is merged, but this worktree has commits after the merged head"
            )
        verdict = self.verdicts.get(tree.path, worktree_closed.NONE)
        return self.coded(tree, verdict.code, (Waiting if verdict.wait else str)(verdict.why) if verdict.why else None)

    def released(self, t: Worktree, merged_for: timedelta) -> bool:  # merged by its PR long enough ago, on base, clean
        p, pr_merged = self.probe(t), t.path not in self.idle
        return agent_lock_released(t.path, t.lock_reason, pr_merged, merged_for, p.on_base, p.stopped, p.dirty)

    def landed(self, t: Worktree) -> bool:
        branch = self.landed_branch
        return bool(branch) and t.branch == branch and not lock_held(t) and on_base(t, self.main, self.base)


def removal_lines(remove: list[Worktree], main: str, run: SweepRun, busy: Busy, idle: dict[str, str]) -> list[str]:
    live_lock = {t.path for t in remove if lock_held(t)}
    lines = []
    for i, tree in enumerate(remove):
        label = tree.branch or tree.head[:8]
        if not run.dry_run and spent(run.budget, run.clock):
            lines.append(
                f"left {len(remove) - i} merged worktree(s) for the next sweep (time budget {run.budget:g}s; "
                "make wt-sweep removes them now)"
            )
            break
        note = tree.note or worktree_rules.Note("merged")
        if run.dry_run:
            ends = "".join(f"; would end {h.words()}" for h in busy.to_end.get(tree.path, []))
            ends += "; would save its changes to refs/rescue/ first" if note.code == "rescue" else ""
            lines.append(f"would remove {tree.path} ({label}){ends}")
            run.report.append(worktree_rules.entry("would remove", tree.path, label, note, ends.lstrip("; ")))
            continue
        began = time.monotonic()
        saved, refused = save_changes(tree, main) if note.code == "rescue" else (None, None)
        run.clock.removing += time.monotonic() - began  # why: the budget counts the save; it can be slow on a big tree
        if refused is None:
            refused, cleanup = remove_one(tree, main, busy, run.clock, saved)
        kept_too = f"; its changes are saved to {saved.ref} and {saved.patch}" if saved else ""
        if refused is not None:
            lines.append(f"kept {tree.path}: {refused}{kept_too}")
            note = worktree_rules.Note(
                "rescue-failed" if saved is None and note.code == "rescue" else "refused", note.since
            )
            run.report.append(worktree_rules.entry("kept", tree.path, label, note, refused + kept_too))
            continue
        plain = "PR merged" if tree.branch else f"detached, commit on origin, untouched {idle_words(tree.path)}"
        why = idle.get(tree.path, plain) + (RELEASED if tree.path in live_lock else "") + kept_too
        lines.append(f"removed {tree.path} ({label}, {why})" + "".join(f"; {c}" for c in cleanup))
        run.report.append(worktree_rules.entry("removed", tree.path, label, note, why))
    return lines


def save_changes(tree: Worktree, main: str) -> tuple[worktree_rules.Rescue | None, str | None]:
    try:
        when = tree.note.since if tree.note and tree.note.since else datetime.now(timezone.utc)
        return worktree_rules.rescue(tree.path, main, when, datetime.now(timezone.utc)), None
    except worktree_rules.RescueError as err:
        return None, f"saving its uncommitted and untracked changes failed: {err}"


def remove_one(
    tree: Worktree, main: str, busy: Busy, clock: Clock, saved: worktree_rules.Rescue | None = None
) -> tuple[str | None, list[str]]:
    """Remove one planned worktree, its time added to clock.removing: (None, notes) once gone, else (why kept, [])."""
    began = time.monotonic()
    try:
        if tree.locked:  # planned only once its lock no longer binds (lock_held), make ready's own included
            unlocked = git_run("worktree", "unlock", tree.path, cwd=main)
            if unlocked.returncode != 0:
                return f"git worktree unlock refused: {unlocked.stderr.strip()}", []
        refused: str | None
        try:
            kept_progress = progress_keep.save(tree.path, main)
        except OSError as err:
            refused = f"copying its progress files failed: {err}"
        else:
            remover = functools.partial(remove_saved, saved=saved) if saved else remove_worktree
            refused = ignored_why(tree.path) or busy.end(tree.path)  # why: ignored files may appear after the plan
            refused = refused or (remover(tree.path, main) if os.path.isdir(tree.path) else None)
        if refused:
            if tree.locked:  # put the lock back as it was, so the refusal changes nothing
                git_run("worktree", "lock", "--reason", tree.lock_reason, tree.path, cwd=main)
            return refused + "".join(f"; {note}" for note in busy.ended.get(tree.path, [])), []
        cleanup = busy.ended.get(tree.path, []) + after_removal(tree, main)
        record_removed(tree)
    finally:
        clock.removing += time.monotonic() - began
    return None, cleanup + [f"progress file {p.name} kept in the main checkout" for p in kept_progress]


def after_removal(tree: Worktree, main: str) -> list[str]:
    """Prune the removed worktree's record and delete its branch when it still points at the worktree's commit.
    A branch no PR took gets -D only when its commit is on a remote branch or absorbed: -d in the main checkout measures
    a branch with no upstream against local main, which may lag origin/main.
    The folder is already gone, so a failure here is reported, one note each, and the sweep goes on."""
    notes = []
    try:
        git("worktree", "prune", cwd=main)
    except GitCommandError as err:
        notes.append(f"worktree prune failed: {err}")
    try:
        if tree.branch and branch_head(tree.branch, main) == tree.head:
            git("branch", branch_delete_flag(tree, main), tree.branch, cwd=main)
    except GitCommandError as err:
        notes.append(f"branch delete failed: {err}")
    return notes


def branch_delete_flag(tree: Worktree, main: str) -> str:
    no_pr = worktree_rules.note_code(tree.note) == worktree_rules.NO_PR
    return "-d" if no_pr and not on_remote(tree, main) and (main, tree.head) not in worktree_git.ABSORBED else "-D"


def remove_saved(path: str, main: str, saved: worktree_rules.Rescue) -> str | None:
    try:
        same = worktree_rules.working_tree(path) == saved.tree
    except worktree_rules.RescueError as err:
        return f"its changes could not be read again: {err}"
    if not same:
        return "changes appeared since they were saved"
    if why := submodule_risk(path):
        return f"not removed ({why})"
    forced = git_run("worktree", "remove", "--force", path, cwd=main)
    return None if forced.returncode == 0 else f"forced remove failed: {forced.stderr.strip()}"


def remove_worktree(path: str, main: str) -> str | None:
    """Remove one planned worktree; None when it is gone, else why it was kept.

    git refuses any worktree with a submodule checked out, and check.sh needs one in every
    worktree. Only that refusal is forced, and only when the worktree is still clean and no
    submodule holds work that exists nowhere else.
    """
    drop_leftovers(path)  # why: git worktree remove refuses any untracked file
    done = git_run("worktree", "remove", path, cwd=main)
    if done.returncode == 0:
        return None
    refusal = done.stderr.strip()
    if "submodule" not in refusal:
        return f"git worktree remove refused: {refusal}"
    if is_dirty(path):
        return "git worktree remove refused: changes appeared since the plan"
    why = submodule_risk(path)
    if why:
        return f"git worktree remove refused ({why})"
    forced = git_run("worktree", "remove", "--force", path, cwd=main)
    return None if forced.returncode == 0 else f"forced remove failed: {forced.stderr.strip()}"


def new(topic: str, agent: str) -> Path:
    """A worktree for `topic` on the branch agent/<agent>/<topic>, from origin/main, its mirrors linked.
    WorktreeError on a bad topic or a folder already there; GitCommandError when git fails."""
    if not TOPIC.fullmatch(topic):
        raise WorktreeError(f"topic must be lower-case letters and digits, words joined by - or _: {topic!r}")
    main = Path(worktrees()[0].path)
    path = main / ".claude" / "worktrees" / topic
    branch = f"agent/{agent}/{topic}"
    if path.exists():
        raise WorktreeError(f"{path} already exists")
    try:
        git("fetch", "-q", "origin", "main", cwd=main)
    except GitCommandError as err:
        print(f"warning: {err}; the worktree starts from origin/main as last fetched", file=sys.stderr)
    git("worktree", "add", "-q", "-b", branch, str(path), "origin/main", cwd=main)
    link_mirrors(path, main, Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=main)))
    init_check_submodules(path, main)
    return path


def init_check_submodules(path: Path, main: Path) -> bool:
    """Check out each CHECK_SUBMODULES entry that is not checked out at path; warn on stderr when one fails.
    Return False when one failed."""
    ok = True
    for rel in CHECK_SUBMODULES:
        if not (path / rel).is_dir() or (path / rel / ".git").exists():  # not a submodule here, or checked out
            continue
        problem = init_submodule(path, rel, main)
        if problem:
            ok = False
            print(
                f"warning: {rel} is not checked out ({problem}); run git submodule update --init {rel}", file=sys.stderr
            )
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_new = sub.add_parser("new", help="create a worktree for a task")
    p_new.add_argument("topic")
    p_new.add_argument("--agent", default="claude")
    p_new.add_argument("--project", default="", help="the wiki/projects page (no .md) of the work, for the portal")
    p_new.add_argument("--lane", default="", help="the lane id on that project, as in 3-L7")
    p_new.add_argument("--what", default="", help="the lane's one-line description, for the status portal")
    p_subs = sub.add_parser("submodules", help="check out the submodules the checks need, if missing")
    p_subs.add_argument("path", nargs="?", default=".", help="the checkout (default: the current folder)")
    p_rm = sub.add_parser("remove", help="remove one worktree: a path or a folder under .claude/worktrees/")
    p_rm.add_argument("path")
    p_rm.add_argument("--force-lock", action="store_true", help="lift a lock whose session still runs")
    p_sweep = sub.add_parser("sweep", help="remove worktrees whose PR is merged")
    p_sweep.add_argument("--dry-run", action="store_true")
    p_sweep.add_argument("--budget", type=float, help="seconds after which no further removal starts")
    p_sweep.add_argument("--keep", action="append", default=[], help="never remove the worktree holding this directory")
    p_sweep.add_argument("--landed", default="", help="the branch make land just merged (main green): no grace wait")
    p_sweep.add_argument(
        "--json",
        action="store_true",
        help="print the lines, the entries and complete (no worktree left unread) as JSON",
    )
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (GitCommandError, WorktreeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    if args.cmd == "new":
        if args.lane and not events.plain_lane(args.lane):  # why: checked before new(), so no worktree is left behind
            raise WorktreeError(f"lane must be a plain id such as P-L16 or S1b, not {args.lane!r}")
        path = new(args.topic, args.agent)
        record_new(args.topic, f"agent/{args.agent}/{args.topic}", args.project, args.lane, args.what)
        print(path)
    elif args.cmd == "submodules":
        try:
            top = git("rev-parse", "--show-toplevel", cwd=args.path)
        except GitCommandError:
            top = ""
        found = worktrees(top) if top else []
        if not found:
            print(f"warning: {args.path} is not a git checkout; no submodules checked out", file=sys.stderr)
            return 1
        common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=top)
        link_mirrors(Path(top), Path(found[0].path), Path(common))
        return 0 if init_check_submodules(Path(top), Path(found[0].path)) else 1
    elif args.cmd == "remove":
        return worktree_remove.cli(sys.modules[__name__], args.path, args.force_lock)
    else:
        report: list[dict] = []
        lines = sweep(args.dry_run, args.keep, args.budget, args.landed, report) or ["no merged worktrees"]
        print(
            json.dumps({"lines": lines, "entries": report, "complete": complete(lines)})
            if args.json
            else "\n".join(lines)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
